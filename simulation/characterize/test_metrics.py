import math
import unittest

from simulation.characterize.metrics import (
    apply_affine, error_summary, fit_affine, interpolate, power_summary, sample_points, transient_summary,
)


class MetricsTests(unittest.TestCase):
    def test_interpolation_and_no_extrapolation(self):
        self.assertEqual(interpolate([0, 2], [1, 5], 1), 3)
        with self.assertRaises(ValueError):
            interpolate([0, 2], [1, 5], 2.1)

    def test_sample_point_signed_errors_and_signed_cancellation(self):
        trace = {"time": [0, 1, 2], "command_v": [0, 0, 0], "terminal_v": [-1, -1, 1],
                 "readout_v": [-2, 0, 2], "terminal_i": [1, 1, 1], "readout_i": [0, 2, 2]}
        points = sample_points(trace, [[0], [2]])
        self.assertEqual(points[0]["tracking_error_v"], -1)
        self.assertEqual(points[0]["voltage_error_v"], -1)
        self.assertEqual(points[0]["current_error_a"], -1)
        summary = error_summary(points)
        self.assertEqual(summary["tracking_error_v"]["mean"], 0)
        self.assertAlmostEqual(summary["tracking_error_v"]["rms"], 1)
        self.assertEqual(summary["current_error_a"]["mean"], 0)

    def test_adaptive_grid_ringing_late_statistics_and_energy(self):
        trace = {"time": [0, 1, 1.5, 3], "command_v": [0, 1, 1, 1],
                 "terminal_v": [0, 0, 2, 0], "readout_v": [0, 0, 2, 0],
                 "terminal_i": [0, 0, 0, 0], "readout_i": [0, 0, 0, 0],
                 "return_v": [0, 0, 1, 1], "supply_w": [2, 2, 2, 2], "return_supply_w": [1, 1, 1, 1]}
        result = transient_summary(trace, 0, 3, 1, [0, 1, 3])
        self.assertEqual(result["window_s"], [0.0, 3.0])
        self.assertEqual(result["power"]["combined"]["energy_j"], 9)
        self.assertEqual(result["signals"]["tracking_error_v"]["max_abs"], 1)
        self.assertAlmostEqual(result["signals"]["tracking_error_v"]["late_mean"], 0)
        self.assertEqual(result["signals"]["tracking_error_v"]["late_peak_to_peak"], 2)
        self.assertEqual(result["delay_errors"][1.0]["tracking_error_v"]["signed_at_delay"], -1)
        self.assertEqual(result["delay_errors"][1.0]["tracking_error_v"]["max_abs"], 1)
        self.assertEqual(result["signals"]["return_v"]["end"], 1)
        self.assertNotIn("settled", result)

    def test_truncated_windows_rejected_and_power_summary_exact(self):
        trace = {"time": [0, 1, 3], "supply_w": [1, 3, 1], "return_supply_w": [2, 2, 2]}
        with self.assertRaises(ValueError):
            transient_summary(trace, -0.1, 1, 0, [])
        power = power_summary(trace, 0, 3)
        self.assertEqual(power["sources"]["supply_w"], {"energy_j": 6, "average_w": 2, "peak_w": 3})
        self.assertEqual(power["combined"], {"energy_j": 12, "average_w": 4, "peak_w": 5})

    def test_affine_fit_and_application(self):
        calibration = fit_affine([0, 1, 2], [2, 4, 6])
        self.assertEqual(calibration, {"gain": 2, "offset": 2})
        self.assertEqual(apply_affine([-1, 3], calibration), [0, 8])
        with self.assertRaises(ValueError):
            fit_affine([1, 1], [2, 3])

    def test_missing_signals_are_reported_as_absent(self):
        result = transient_summary({"time": [0, 1], "supply_w": [1, 3]}, 0, 1, 0.25, [0])
        self.assertNotIn("tracking_error_v", result["signals"])
        self.assertEqual(result["power"]["sources"]["supply_w"]["energy_j"], 2)

    def test_large_adaptive_grid(self):
        time = [i / 1000 for i in range(10001)]
        trace = {"time": time, "command_v": [0.0] * len(time), "terminal_v": [float(i % 7) for i in range(len(time))]}
        points = sample_points(trace, [[0.1234, 5.4321]])
        self.assertAlmostEqual(points[0]["terminal_v"], (4.4 + 0.1) / 2)
        stats = transient_summary(trace, 0.1, 9.9, 5, [1])
        self.assertEqual(stats["window_s"], [0.1, 9.9])


if __name__ == "__main__":
    unittest.main()
