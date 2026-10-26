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


    def test_dyn02_settling_passes_when_cleanly_settled_within_1ms(self):
        # 2 ms observation, DAC step from 0.379 to 0.400 V, tau = 150 us.
        # Signal enters 0.5 mV band around 0.56 ms < 1 ms.
        period = 0.002
        dt = 0.00002
        n = round(period / dt) + 1
        times = [round(i * dt, 8) for i in range(n)]
        tau = 0.00015
        volts = [0.40 - 0.021 * math.exp(-t / tau) for t in times]
        current = [0.002 - 0.0002 * math.exp(-t / tau) for t in times]
        schedule = make_schedule([0.4], [[0.0012, 0.0013, 0.0014, 0.0015]], period=period)
        limits = {"settling_band_v": 0.0005, "settling_limit_s": 0.001,
                  "settling_current_band_a": 1.75e-6}
        data = trace(times, volts, current=current, command=[0.4] * n)
        result = evaluate_trace(experiment(limits), condition(dt), schedule, data)
        self.assertEqual("PASS", result["status"])
        settling = next(m for m in result["metrics"] if m["id"] == "settling_s")
        self.assertEqual("PASS", settling["status"])
        self.assertLess(settling["value"], 0.001)
        self.assertGreater(settling["margin"], 0.0)
        self.assertTrue(settling["settled"])
        self.assertAlmostEqual(0.40, settling["voltage_settled_value_v"], places=4)

    def test_dyn02_settling_fails_when_settling_is_slow_or_rings(self):
        period = 0.0025
        dt = 0.00002
        n = round(period / dt) + 1
        times = [round(i * dt, 8) for i in range(n)]
        schedule = make_schedule([0.4], [[0.0012, 0.0013, 0.0014, 0.0015]], period=period)
        limits = {"settling_band_v": 0.0005, "settling_limit_s": 0.001,
                  "settling_current_band_a": 1.75e-6}

        # Case A: Slow exponential (tau = 600 us -> does not settle to 0.5 mV until > 2 ms)
        slow_volts = [0.40 - 0.021 * math.exp(-t / 0.0006) for t in times]
        result_slow = evaluate_trace(experiment(limits), condition(dt), schedule,
                                     trace(times, slow_volts, command=[0.4] * n))
        settling_slow = next(m for m in result_slow["metrics"] if m["id"] == "settling_s")
        self.assertEqual("FAIL", settling_slow["status"])
        self.assertGreater(settling_slow["value"], 0.001)
        self.assertLess(settling_slow["margin"], 0.0)

        # Case B: Damped ringing that persists beyond 1 ms
        ring_volts = [0.40 - 0.021 * math.exp(-t / 0.0008) * math.cos(2 * math.pi * 1500 * t) for t in times]
        result_ring = evaluate_trace(experiment(limits), condition(dt), schedule,
                                     trace(times, ring_volts, command=[0.4] * n))
        settling_ring = next(m for m in result_ring["metrics"] if m["id"] == "settling_s")
        self.assertEqual("FAIL", settling_ring["status"])

    def test_dyn02_settling_passes_while_command_tracking_fails_on_offset(self):
        # Separation of concerns test:
        # Commanded voltage is 0.40 V, but terminal settles cleanly to 0.38 V (20 mV error).
        # Command allowance is 5 mV, so command_v must FAIL.
        # DYN-02 settling is measured against the settled response (0.38 V), so settling MUST PASS.
        period = 0.002
        dt = 0.00002
        n = round(period / dt) + 1
        times = [round(i * dt, 8) for i in range(n)]
        tau = 0.0001
        volts = [0.380 - 0.021 * math.exp(-t / tau) for t in times]
        schedule = make_schedule([0.40], [[0.0012, 0.0013, 0.0014, 0.0015]], period=period)
        limits = {
            "command_v": {"absolute": 0.005, "relative": 0.0},
            "settling_band_v": 0.0005,
            "settling_limit_s": 0.001,
            "settling_current_band_a": 1.75e-6,
        }
        data = trace(times, volts, command=[0.40] * n)
        result = evaluate_trace(experiment(limits), condition(dt), schedule, data)
        # Tracking must fail:
        tracking = next(m for m in result["metrics"] if m["id"] == "command_v")
        self.assertEqual("FAIL", tracking["status"])
        self.assertAlmostEqual(0.02, tracking["value"], places=3)
        self.assertLess(tracking["margin"], 0.0)
        # Settling must pass (measured against settled response ~0.38 V):
        settling = next(m for m in result["metrics"] if m["id"] == "settling_s")
        self.assertEqual("PASS", settling["status"])
        self.assertLess(settling["value"], 0.001)
        self.assertGreater(settling["margin"], 0.0)
        self.assertAlmostEqual(0.380, settling["voltage_settled_value_v"], places=4)
        # Overall status is FAIL because tracking failed, while settling passed independently:
        self.assertEqual("FAIL", result["status"])

    def test_dyn02_settling_fails_when_current_readout_rings_even_if_voltage_settles(self):
        # SIM-07 deliberate failure: voltage settles cleanly, but current readout rings slowly.
        period = 0.0025
        dt = 0.00002
        n = round(period / dt) + 1
        times = [round(i * dt, 8) for i in range(n)]
        # Voltage settles fast (tau = 50 us, settled by 0.3 ms):
        volts = [0.40 - 0.021 * math.exp(-t / 0.00005) for t in times]
        # Current rings with underdamped oscillation persisting beyond 1 ms:
        current = [0.002 + 0.0001 * math.exp(-t / 0.001) * math.sin(2 * math.pi * 2000 * t) for t in times]
        schedule = make_schedule([0.4], [[0.0012, 0.0013, 0.0014, 0.0015]], period=period)
        limits = {"settling_band_v": 0.0005, "settling_limit_s": 0.001,
                  "settling_current_band_a": 1.75e-6}
        data = trace(times, volts, current=current, command=[0.4] * n)
        result = evaluate_trace(experiment(limits), condition(dt), schedule, data)
        settling = next(m for m in result["metrics"] if m["id"] == "settling_s")
        self.assertEqual("FAIL", settling["status"])
        self.assertLess(settling["voltage_settling_s"], 0.001)
        self.assertGreater(settling["current_settling_s"], 0.001)

    def test_dyn02_settling_invalid_on_insufficient_horizon_or_nonfinite(self):
        period = 0.002
        dt = 0.00002
        n = round(period / dt) + 1
        times = [round(i * dt, 8) for i in range(n)]
        volts = [0.40] * n
        schedule = make_schedule([0.4], [[0.0012]], period=period)
        limits = {"settling_band_v": 0.0005, "settling_limit_s": 0.001}
        # Nonfinite in reported current:
        bad_i = trace(times, volts, reported_current=[0.002] * (n - 1) + [float("nan")], command=[0.4] * n)
        self.assertEqual("INVALID", evaluate_trace(experiment(limits), condition(dt), schedule, bad_i)["status"])
        # Horizon shorter than limit (e.g. limit is 0.0025 s but period is 0.002 s):
        limits_long = {"settling_band_v": 0.0005, "settling_limit_s": 0.0025}
        good_data = trace(times, volts, command=[0.4] * n)
        res = evaluate_trace(experiment(limits_long), condition(dt), schedule, good_data)
        self.assertEqual("INVALID", res["status"])
        self.assertEqual("INVALID", next(m for m in res["metrics"] if m["id"] == "settling_s")["status"])


if __name__ == "__main__":
    unittest.main()

