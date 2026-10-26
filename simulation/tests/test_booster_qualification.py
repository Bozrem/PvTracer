"""Unit tests for dual-feedback booster qualification and baseline regression."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from simulation.diagnostics.booster_qualification import (
    BJT_LIB,
    CANDIDATE_CIR,
    DEFAULT_NGSPICE,
    OPA2310_TEMPERATURE_BOUNDS,
    ORIGINAL_BOOSTER_CIR,
    _analyze_loop_data,
    evaluate_corners,
    evaluate_transient,
    qualify_candidate,
)


@unittest.skipUnless(shutil.which("ngspice") or Path(DEFAULT_NGSPICE).is_file(), "ngspice not installed")
class BoosterQualificationTests(unittest.TestCase):
    def test_candidate_passes_at_17ma(self):
        """Candidate dual-feedback booster passes all DYN-01, DYN-03, PWR-01 specs at 17 mA."""
        with tempfile.TemporaryDirectory() as tmpdir:
            work_dir = Path(tmpdir)
            result = qualify_candidate(
                name="cand_17ma",
                r2=0.30,
                rfb=10000.0,
                c6=22e-9,
                step_current=0.017,
                ngspice_bin=DEFAULT_NGSPICE,
                output_dir=work_dir,
            )
            self.assertEqual(result["status"], "PASS")
            self.assertTrue(result["stability_pass"])
            self.assertTrue(result["transient_pass"])

            metrics = result["summary_metrics"]

            # Complete loop stability: nominal PM >= 60 deg, GM >= 10 dB
            self.assertGreaterEqual(metrics["minimum_phase_margin_deg"], 60.0)
            self.assertAlmostEqual(metrics["complete_loop_pm_0ma_deg"], 65.7, delta=0.5)
            self.assertGreaterEqual(metrics["complete_loop_pm_full_load_deg"], 60.0)
            self.assertGreaterEqual(metrics["minimum_gain_margin_db"], 10.0)

            # Diagnostic outer loop crossover <= 1000 Hz target
            self.assertLessEqual(metrics["diagnostic_outer_loop_crossover_0ma_hz"], 1000.0)

            # Transient step: peak <= 20 mV, 1ms dev <= 1.0 mV, settle <= 1.0 ms
            self.assertTrue(metrics["step_pass"])
            self.assertLessEqual(abs(metrics["step_peak_dev_mv"]), 20.0)
            self.assertLessEqual(abs(metrics["step_dev_1ms_mv"]), 1.0)
            self.assertLessEqual(metrics["step_settle_time_ms"], 1.0)

            # Transient release: peak <= 20 mV, 1ms dev <= 1.0 mV, settle <= 1.0 ms
            self.assertTrue(metrics["release_pass"])
            self.assertLessEqual(abs(metrics["release_peak_dev_mv"]), 20.0)
            self.assertLessEqual(abs(metrics["release_dev_1ms_mv"]), 1.0)
            self.assertLessEqual(metrics["release_settle_time_ms"], 1.0)

            # Power < 50 mW
            self.assertLessEqual(metrics["quiescent_power_mw"], 50.0)

    def test_candidate_fails_at_25ma_on_release_and_reproduces_independent_review(self):
        """At 25 mA, candidate fails on load release (+2.36 mV residual at 1 ms), reproducing independent review."""
        with tempfile.TemporaryDirectory() as tmpdir:
            work_dir = Path(tmpdir)
            result = qualify_candidate(
                name="cand_25ma",
                r2=0.30,
                rfb=10000.0,
                c6=22e-9,
                step_current=0.025,
                ngspice_bin=DEFAULT_NGSPICE,
                output_dir=work_dir,
            )
            # Overall status must be FAIL
            self.assertEqual(result["status"], "FAIL")
            self.assertTrue(result["stability_pass"])
            self.assertFalse(result["transient_pass"])

            metrics = result["summary_metrics"]

            # Independent review reproduction with vendor model: complete-loop ~65.7 deg at 0 mA
            self.assertAlmostEqual(metrics["complete_loop_pm_0ma_deg"], 65.7, delta=0.5)

            # Step passes DYN-03
            self.assertTrue(metrics["step_pass"])
            self.assertLessEqual(abs(metrics["step_dev_1ms_mv"]), 1.0)

            # Release FAILS DYN-03: reproduces +2.36 mV residual at 1 ms (exceeds 1.0 mV limit)
            self.assertFalse(metrics["release_pass"])
            self.assertAlmostEqual(metrics["release_dev_1ms_mv"], 2.36, delta=0.2)
            self.assertGreater(metrics["release_dev_1ms_mv"], 1.0)
            self.assertGreater(metrics["release_settle_time_ms"], 1.0)

    def test_baseline_booster_fails_at_tight_tolerances(self):
        """Regression test: original booster.cir fails DYN-03 at tight tolerances (reltol=1e-5, tmax=1u)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            work_dir = Path(tmpdir)
            res = evaluate_transient(
                r2=1e-3,
                rfb=0.0,
                c6=1e-9,
                rbleed=1000.0,
                r9=100.0,
                step_current=0.025,
                circuit_path=ORIGINAL_BOOSTER_CIR,
                subckt_name="VCOMP_BOOSTER",
                reltol=1e-5,
                tmax=1e-6,
                cshunt=0.0,
                ngspice_bin=DEFAULT_NGSPICE,
                work_dir=work_dir,
            )
            self.assertEqual(res["status"], "FAIL")
            self.assertFalse(res["transient_pass"])
            # Step or release fails to settle within 1 ms band
            step = res["step"]
            self.assertFalse(step["pass"])
            # Step settling time is ~10 ms (severely ringing) and 1ms deviation > 1.0 mV
            self.assertGreater(step["settle_time_ms"], 1.0)
            self.assertGreater(abs(step["dev_1ms_mv"]), 1.0)

    def test_sim07_outcome_rules_missing_crossing_is_invalid(self):
        """Under SIM-07, missing unity crossing or missing gain margin crossing is INVALID, never PASS."""
        # 1. Curve entirely below unity gain (no unity crossing)
        freqs = [1.0, 10.0, 100.0, 1000.0]
        re = [0.1, 0.05, 0.01, 0.001]
        im = [0.0, 0.0, 0.0, 0.0]
        res = _analyze_loop_data(freqs, re, im)
        self.assertEqual(res["status"], "INVALID")
        self.assertIn("SIM-07", res["reason"])

        # 2. Curve with unity crossing but phase never crosses -180 deg (GM undefined)
        re2 = [2.0, 1.5, 0.5, 0.1]
        im2 = [-0.1, -0.1, -0.1, -0.1]  # phase stays near 0 deg
        res2 = _analyze_loop_data(freqs, re2, im2)
        self.assertEqual(res2["status"], "INVALID")
        self.assertIn("SIM-07", res2["reason"])
        self.assertIsNone(res2["gain_margin_db"])

    def test_corner_sweep_passes_dyn01_corner_limits(self):
        """Corner sweep over supply, temp, BJT BF, C3/C7, ESR, and tolerances meets corner PM >= 45 deg, GM >= 10 dB."""
        with tempfile.TemporaryDirectory() as tmpdir:
            work_dir = Path(tmpdir)
            report = evaluate_corners(
                circuit_path=CANDIDATE_CIR,
                subckt_name="VCOMP_BOOSTER_DUAL_FB",
                step_current=0.017,
                ngspice_bin=DEFAULT_NGSPICE,
                work_dir=work_dir,
            )
            self.assertEqual(report["status"], "PASS")
            self.assertTrue(report["corners_pass"])
            self.assertGreaterEqual(report["minimum_phase_margin_deg"], 45.0)
            self.assertGreaterEqual(report["minimum_gain_margin_db"], 10.0)
            self.assertGreaterEqual(report["corners_evaluated_count"], 20)
            self.assertIn("opa2310_temperature_bounds", report)
            temp_corners = [c for c in report["details"] if "temp" in c["corner_name"]]
            self.assertEqual(len(temp_corners), 2)
            for tc in temp_corners:
                self.assertIn("temperature_limitations", tc)

    def test_vendor_model_provenance_and_manifest(self):
        """MMBT3904 vendor model file exists, is non-empty, and matches manifest.json entry."""
        self.assertTrue(BJT_LIB.is_file(), f"Missing vendor model file {BJT_LIB}")
        content = BJT_LIB.read_bytes()
        computed_hash = hashlib.sha256(content).hexdigest()

        manifest_path = BJT_LIB.parent / "manifest.json"
        self.assertTrue(manifest_path.is_file())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        entries = [m for m in manifest["models"] if m["name"] == "MMBT3904"]
        self.assertEqual(len(entries), 1, "MMBT3904 must have exactly one entry in manifest.json")
        entry = entries[0]
        self.assertEqual(entry["local_file"], "mmbt3904.lib")
        self.assertEqual(entry["sha256"], computed_hash)
        self.assertEqual(entry["pin_order"], "C B E")
        self.assertIn("source_url", entry)
        self.assertTrue(entry["source_url"].startswith("https://"))
        self.assertGreater(len(entry["limitations"]), 0)

    def test_opa2310_temperature_bounds_documented(self):
        """OPA2310 temperature behavior documented with explicit datasheet bounds."""
        self.assertTrue(OPA2310_TEMPERATURE_BOUNDS["model_is_temperature_invariant"])
        self.assertEqual(OPA2310_TEMPERATURE_BOUNDS["vos_drift_max_uv_per_c"], 2.5)
        self.assertEqual(OPA2310_TEMPERATURE_BOUNDS["max_vos_shift_precision_range_uv"], 100.0)
        self.assertEqual(OPA2310_TEMPERATURE_BOUNDS["max_vos_shift_precision_range_mv"], 0.1)
        self.assertLessEqual(OPA2310_TEMPERATURE_BOUNDS["max_quiescent_power_increase_at_3v3_mw"], 5.0)


if __name__ == "__main__":
    unittest.main()
