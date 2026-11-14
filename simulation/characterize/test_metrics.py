import math
import unittest

from simulation.characterize.metrics import (
    apply_affine, error_summary, fit_affine, interpolate, power_summary, sample_points, sweep_settling, transient_summary,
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

    def test_sweep_settling_interpolates_last_exit_and_combines_signals(self):
        # The first transition returns to band at 0.012 s; voltage rings back
        # out at 0.014 s, so its final crossing (0.0155 s) is the estimate.
        t = [i / 1000 for i in range(31)]
        v = [0.0 if x < .01 else (.001 if x < .012 else
             (.00025 if x < .014 else (.001 if x < .016 else 0.0))) for x in t]
        ri = [0.0 if x < .01 else (.0002 if x < .011 else 0.0) for x in t]
        trace = {"time": t, "terminal_v": v, "readout_i": ri}
        points = [{"point_index": 0, "command_v": 1.0, "sample_times_s": [.007]},
                  {"point_index": 1, "command_v": .5, "sample_times_s": [.017]}]
        result = sweep_settling(trace, points, [.005, .010], .030, current_full_scale_a=.01)
        row = result["points"][1]
        self.assertEqual(row["status"], "settled")
        self.assertAlmostEqual(row["signals"]["terminal_v"]["settle_s"], .0055)
        self.assertEqual(row["limiting_signal"], "terminal_v")
        self.assertAlmostEqual(row["settle_s"], .0055)
        self.assertAlmostEqual(row["reference_window_s"][0], .025)
        self.assertEqual(row["reference_window_s"][1], .030)

    def test_sweep_settling_uncertain_short_reference_and_no_transition(self):
        trace = {"time": [0, .005, .01, .015, .02], "terminal_v": [0, 0, 0, 0, 0],
                 "readout_i": [0, 0, 0, 0, 0]}
        points = [{"point_index": 0, "command_v": 1, "sample_times_s": [.004]},
                  {"point_index": 1, "command_v": 1, "sample_times_s": [.009]},
                  {"point_index": 2, "command_v": 0, "sample_times_s": [.019]}]
        result = sweep_settling(trace, points, [0, .005, .015], .02, current_full_scale_a=.01)
        self.assertEqual(result["points"][1]["status"], "no_transition")
        self.assertIsNone(result["points"][1]["reference_window_s"])
        self.assertEqual(result["points"][2]["status"], "reference_uncertain")
        self.assertIsNone(result["points"][2]["signals"]["terminal_v"]["reference"])

    def test_sweep_settling_unstable_tail_is_uncertain_with_candidate_reference(self):
        t = [i / 1000 for i in range(31)]
        v = [0.0002 if .025 <= x <= .03 and int(x * 1000) % 2 else 0.0 for x in t]
        trace = {"time": t, "terminal_v": v, "readout_i": [0.0] * len(t)}
        points = [{"point_index": 0, "command_v": 1, "sample_times_s": [.007]},
                  {"point_index": 1, "command_v": 0, "sample_times_s": [.029]}]
        result = sweep_settling(trace, points, [.005, .010], .030, current_full_scale_a=.01)
        signal = result["points"][1]["signals"]["terminal_v"]
        self.assertEqual(signal["status"], "reference_uncertain")
        self.assertAlmostEqual(signal["tail_peak_to_peak"], .0002)
        self.assertIsNotNone(signal["reference"])

    def test_sweep_settling_accepts_nominal_10ms_dwell(self):
        trace = {"time": [0, .005, .01, .015, .02], "terminal_v": [0] * 5, "readout_i": [0] * 5}
        points = [{"point_index": 0, "command_v": 1, "sample_times_s": [.004]},
                  {"point_index": 1, "command_v": 0, "sample_times_s": [.019]}]
        result = sweep_settling(trace, points, [0, .01000000000000002], .02, current_full_scale_a=.01)
        self.assertEqual(result["points"][1]["status"], "settled")

    def test_sweep_settling_cutoff_is_last_sample(self):
        t = [i / 1000 for i in range(31)]
        v = [0.0 if x < .01 else (.001 if x < .014 else 0.0) for x in t]
        trace = {"time": t, "terminal_v": v, "readout_i": [0.0] * len(t)}
        points = [{"point_index": 0, "command_v": 1, "sample_times_s": [.007]},
                  {"point_index": 1, "command_v": 0, "sample_times_s": [.012, .013]}]
        result = sweep_settling(trace, points, [.005, .010], .030, current_full_scale_a=.01)
        row = result["points"][1]
        self.assertEqual(row["last_sample_s"], .013)
        self.assertEqual(row["status"], "not_settled")


if __name__ == "__main__":
    unittest.main()
