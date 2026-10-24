import math
import unittest

from simulation.pvtracer_sim.screening.metrics import evaluate_trace


def experiment(limits=None, isc=2.0, resistance=10.0, capacitance=0.0):
    return {"source": {"isc_a": isc, "resistance_ohm": resistance,
                       "capacitance_f": capacitance},
            "limits": {"voltage_readout_v": {"absolute": 0.05, "relative": 0},
                       "current_readout_a": {"absolute": 0.05, "relative": 0},
                       "command_v": {"absolute": 0.05, "relative": 0},
                       **(limits or {})}}


def condition(dt=0.25):
    return {"max_timestep_s": dt}


def make_schedule(commands, sample_times, period=1.0):
    points = []
    for i, (command, times) in enumerate(zip(commands, sample_times)):
        step = i * period
        points.append({"index": i, "command_v": command, "step_at_s": step,
                       "sample_times_s": times, "observation_end_s": step + period})
    return {"points": points, "stop_s": len(commands) * period}


def trace(times, voltage, current=None, reported_voltage=None, reported_current=None,
          command=None):
    if current is None:
        current = [2.0 - v / 10.0 for v in voltage]
    if reported_voltage is None:
        reported_voltage = list(voltage)
    if reported_current is None:
        reported_current = list(current)
    if command is None:
        command = [0.0] * len(times)
    return {"time": list(times), "truth_v": list(voltage), "truth_i": list(current),
            "reported_v": list(reported_voltage), "reported_i": list(reported_current),
            "command_v": list(command)}


class ScreeningMetricsTests(unittest.TestCase):
    def test_signed_faults_cross_the_declared_boundary(self):
        schedule = make_schedule([0], [[0.5]])
        for signed_error, expected in [(0.124, "PASS"), (0.125, "PASS"),
                                       (0.126, "FAIL"), (-0.124, "PASS"),
                                       (-0.125, "PASS"), (-0.126, "FAIL")]:
            with self.subTest(signed_error=signed_error):
                data = trace([0, 0.25, 0.5, 0.75, 1], [0] * 5,
                             reported_voltage=[signed_error] * 5)
                result = evaluate_trace(experiment({"voltage_readout_v": {"absolute": 0.125, "relative": 0}}),
                                        condition(), schedule, data)
                metric = next(m for m in result["metrics"] if m["id"] == "voltage_readout_v")
                self.assertEqual(expected, metric["status"])
                self.assertAlmostEqual(0.125 - abs(signed_error), metric["margin"])

    def test_preconditioning_is_not_a_hidden_startup_qualification(self):
        schedule = {"points": [{"index": 0, "command_v": 0.0, "step_at_s": 0.5,
                                 "sample_times_s": [0.75], "observation_end_s": 1.0}], "stop_s": 1.0}
        data = trace([0.25, 0.5, 0.75, 1.0], [10, 0, 0, 0])
        result = evaluate_trace(experiment({"terminal_max_v": 0.1}), condition(), schedule, data)
        self.assertEqual("PASS", result["status"])
        self.assertFalse(result["coverage"]["precondition_fully_observed"])
        self.assertEqual(0.5, result["coverage"]["required_start_s"])
        self.assertEqual(0.0, next(m for m in result["metrics"] if m["id"] == "terminal_max_v")["value"])

    def test_command_accuracy_uses_actual_terminal_voltage(self):
        schedule = make_schedule([1.0], [[0.5]])
        data = trace([0, 0.25, 0.5, 0.75, 1], [0.8] * 5, command=[1.0] * 5)
        result = evaluate_trace(experiment(), condition(), schedule, data)
        metric = next(m for m in result["metrics"] if m["id"] == "command_v")
        self.assertEqual("FAIL", metric["status"])
        self.assertAlmostEqual(0.2, metric["value"])
        self.assertAlmostEqual(-0.2, result["samples"][0]["command_error_v"])
        self.assertEqual(0.0, result["samples"][0]["command_signal_error_v"])

    def test_averaged_accuracy_passes_when_raw_acquisitions_cancel(self):
        times = [i * 0.25 for i in range(5)]
        voltage = [0.0] * 5
        reported = [0.0, 0.2, -0.2, 0.0, 0.0]
        schedule = make_schedule([0.0], [[0.25, 0.5]])
        data = trace(times, voltage, reported_voltage=reported)
        result = evaluate_trace(experiment(), condition(), schedule, data)
        self.assertEqual("PASS", result["status"])
        voltage_metric = next(m for m in result["metrics"] if m["id"] == "voltage_readout_v")
        self.assertEqual(0.0, voltage_metric["value"])
        self.assertEqual([0.2, -0.2], result["samples"][0]["raw_voltage_errors_v"])

        limits = {"raw_voltage_readout_v": {"absolute": 0.1, "relative": 0}}
        result = evaluate_trace(experiment(limits), condition(), schedule, data)
        raw = next(m for m in result["metrics"] if m["id"] == "raw_voltage_readout_v")
        self.assertEqual("FAIL", raw["status"])
        self.assertAlmostEqual(0.2, raw["maximum_absolute_error"])
        self.assertEqual("FAIL", result["status"])

    def test_error_limit_and_margin_belong_to_worst_relative_point(self):
        limits = {"voltage_readout_v": {"absolute": 0.1, "relative": 0.1}}
        schedule = make_schedule([0, 0], [[0.25], [1.5]])
        times = [i * 0.25 for i in range(9)]
        truth_v = [0, 0, 1, 1, 1, 1, 1, 1, 1]
        reported_v = [0, 0, 1, 1, 1, 1, 1.25, 1, 1]
        result = evaluate_trace(experiment(limits), condition(), schedule,
                                trace(times, truth_v, reported_voltage=reported_v))
        metric = next(m for m in result["metrics"] if m["id"] == "voltage_readout_v")
        self.assertEqual("FAIL", metric["status"])
        self.assertAlmostEqual(0.2, metric["limit"])  # point 1: 0.1 + 0.1*1
        self.assertAlmostEqual(-0.05, metric["margin"])
        self.assertEqual(1, metric["worst_error"]["point_index"])

    def test_isc_exact_zero_unique_bracket_ambiguity_and_capacitance(self):
        limits = {"isc_a": {"absolute": 1e-12, "relative": 0}}
        schedule = make_schedule([-1, 0, 1], [[0.5], [1.5], [2.5]])
        times = [i * 0.25 for i in range(13)]
        values = [-1, -1, -1, -1, 0, 0, 0, 0, 1, 1, 1, 1, 1]
        data = trace(times, values, current=[2 - v / 10 for v in values])
        result = evaluate_trace(experiment(limits), condition(), schedule, data)
        isc = next(m for m in result["metrics"] if m["id"] == "isc_a")
        self.assertEqual("PASS", isc["status"])
        self.assertAlmostEqual(2.0, isc["measured_isc_a"])
        self.assertAlmostEqual(2.0, isc["truth_isc_a"])
        self.assertAlmostEqual(0.0, isc["value"])

        # A curve that never reaches or brackets zero is invalid, while unrelated
        # accuracy failures remain in the result.
        schedule2 = make_schedule([1, 2], [[0.5], [1.5]])
        nozero = trace(times[:9], [1] * 9)
        nozero["reported_v"][2] = 1.2
        result = evaluate_trace(experiment(limits), condition(), schedule2, nozero)
        self.assertEqual("INVALID", result["status"])
        self.assertEqual("FAIL", next(m for m in result["metrics"] if m["id"] == "voltage_readout_v")["status"])
        self.assertEqual("INVALID", next(m for m in result["metrics"] if m["id"] == "isc_a")["status"])

        multi = make_schedule([-1, 1, -1, 1], [[0.5], [1.5], [2.5], [3.5]])
        t4 = [i * 0.25 for i in range(17)]
        v4 = [-1] * 4 + [1] * 4 + [-1] * 4 + [1] * 5
        result = evaluate_trace(experiment(limits), condition(), multi, trace(t4, v4))
        self.assertEqual("INVALID", next(m for m in result["metrics"] if m["id"] == "isc_a")["status"])

        result = evaluate_trace(experiment(limits, capacitance=1e-6), condition(), schedule, data)
        self.assertEqual("INVALID", next(m for m in result["metrics"] if m["id"] == "isc_a")["status"])

    def test_sampled_pmax_uses_products_of_point_means_and_analytic_source_oracle(self):
        limits = {"sampled_pmax_w": {"absolute": 0, "relative": 0}}
        schedule = make_schedule([0], [[0.25, 0.5]])
        times = [0, 0.25, 0.5, 0.75, 1]
        data = trace(times, [0, 2, 4, 0, 0], current=[2, 1, 3, 2, 2])
        result = evaluate_trace(experiment(limits), condition(), schedule, data)
        pmax = next(m for m in result["metrics"] if m["id"] == "sampled_pmax_w")
        self.assertEqual("PASS", pmax["status"])
        self.assertEqual(6.0, pmax["truth_sampled_pmax_w"])  # mean(V)=3, mean(I)=2
        self.assertEqual(10.0, pmax["analytic_continuous_pmax_w"])

    def test_extrema_use_full_trace_and_settling_rejects_final_singleton(self):
        limits = {"terminal_min_v": -0.5, "terminal_max_v": 1.0,
                  "settling_band_v": 0.1, "settling_limit_s": 0.8}
        times = [i * 0.25 for i in range(5)]
        volts = [0, 0, 0, 0, 1]
        schedule = make_schedule([1], [[0.25]])
        result = evaluate_trace(experiment(limits), condition(), schedule,
                                trace(times, volts, command=[1] * len(times)))
        self.assertEqual("FAIL", result["status"])
        high = next(m for m in result["metrics"] if m["id"] == "terminal_max_v")
        self.assertEqual(1, high["value"])
        settling = next(m for m in result["metrics"] if m["id"] == "settling_s")
        self.assertEqual("FAIL", settling["status"])

    def test_invalid_trace_shapes_timing_and_nonfinite_values(self):
        schedule = make_schedule([0], [[0.5]])
        good = trace([0, 0.25, 0.5, 0.75, 1], [0] * 5)
        for broken in (
            {**good, "truth_i": [0]},
            {**good, "time": [0, 0.25, 0.25, 0.75, 1]},
            {**good, "time": [0, 0.5, 0.75, 1, 1.25]},
            {**good, "reported_v": [0, 0, math.nan, 0, 0]},
            {**good, "time": [0, 0.3, 0.6, 0.9, 1.2]},
        ):
            with self.subTest(broken=broken):
                self.assertEqual("INVALID", evaluate_trace(experiment(), condition(), schedule, broken)["status"])


if __name__ == "__main__":
    unittest.main()
