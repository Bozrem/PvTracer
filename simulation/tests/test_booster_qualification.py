"""Unit tests for dual-feedback booster qualification."""
import shutil
import tempfile
import unittest
from pathlib import Path

from simulation.diagnostics.booster_qualification import (
    DEFAULT_NGSPICE,
    qualify_candidate,
)


@unittest.skipUnless(shutil.which("ngspice") or Path(DEFAULT_NGSPICE).is_file(), "ngspice not installed")
class BoosterDualFeedbackQualificationTests(unittest.TestCase):
    def test_dual_feedback_booster_meets_stability_and_transient_specs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            work_dir = Path(tmpdir)
            result = qualify_candidate(
                "test_r2_0p30_rfb_10k_c6_22n",
                r2=0.30,
                rfb=10000.0,
                c6=22e-9,
                ngspice_bin=DEFAULT_NGSPICE,
                output_dir=work_dir,
            )
            self.assertEqual(result["status"], "PASS")
            self.assertTrue(result["stability_pass"])
            self.assertTrue(result["transient_pass"])

            metrics = result["summary_metrics"]
            # Phase margin >= 60 deg across all conditions
            self.assertGreaterEqual(metrics["minimum_phase_margin_deg"], 60.0)
            self.assertGreaterEqual(metrics["outer_loop_pm_0ma_deg"], 60.0)
            self.assertGreaterEqual(metrics["outer_loop_pm_25ma_deg"], 60.0)
            self.assertGreaterEqual(metrics["combined_loop_pm_0ma_deg"], 60.0)
            self.assertGreaterEqual(metrics["combined_loop_pm_25ma_deg"], 60.0)

            # Outer loop crossover <= 1000 Hz
            self.assertLessEqual(metrics["outer_loop_crossover_0ma_hz"], 1000.0)
            self.assertLessEqual(metrics["outer_loop_crossover_25ma_hz"], 1000.0)

            # Gain margin >= 10 dB
            if isinstance(metrics["minimum_gain_margin_db"], (int, float)):
                self.assertGreaterEqual(metrics["minimum_gain_margin_db"], 10.0)

            # Transient excursion <= 20 mV
            self.assertLessEqual(metrics["transient_peak_to_peak_mv"], 20.0)

            # Quiescent power < 3 mW
            self.assertLessEqual(metrics["quiescent_power_mw"], 3.0)

            # DC regulation error < 0.5 mV
            self.assertLessEqual(metrics["dc_regulation_error_uv"], 500.0)


if __name__ == "__main__":
    unittest.main()
