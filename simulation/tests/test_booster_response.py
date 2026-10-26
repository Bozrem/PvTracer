"""Focused checks for the standalone booster-response diagnostic metrics."""
import unittest
import tempfile
from pathlib import Path

from simulation.diagnostics.booster_response import (
    analyze_transient, validate_loop_measurement_convention,
)
from simulation.pvtracer_sim.measurements import MeasurementError, _read_wrdata


class BoosterResponseDiagnosticTests(unittest.TestCase):
    def test_transition_windows_cover_each_load_and_release_with_ten_ms_horizon(self):
        times = [i * 0.001 for i in range(71)]
        data = {"time": times, "v(vcomp)": [0.2501] * len(times),
                "i_load": [0.0] * len(times), "p_supply": [0.08] * len(times)}
        result = analyze_transient(data)
        self.assertEqual(len(result["edges"]), 6)
        self.assertEqual([edge["load_a"] for edge in result["edges"]],
                         [0.017, 0.017, 0.020, 0.020, 0.025, 0.025])
        self.assertEqual([edge["direction"] for edge in result["edges"]],
                         ["load", "release"] * 3)
        self.assertTrue(all(edge["residual_abs_v_10ms"] < 0.00011 for edge in result["edges"]))

    def test_loop_sign_validation_accepts_negative_feedback_and_rejects_wrong_sign(self):
        result = validate_loop_measurement_convention()
        self.assertEqual(result["status"], "PASS")
        self.assertTrue(result["wrong_return_sign_rejected"])
        self.assertGreater(result["phase_margin_deg"], 0)
        self.assertGreater(result["crossover_hz"], 0)

    def test_shared_reader_rejects_duplicate_time_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.dat"
            path.write_text("time vcomp\n0 0.25\n0.01 0.24\n0.01 0.251\n0.02 0.25\n")
            with self.assertRaisesRegex(MeasurementError, "not strictly increasing"):
                _read_wrdata(path)


if __name__ == "__main__":
    unittest.main()
