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

    def test_isc_extrapolation_passes_on_ideal_curve_within_3mv(self):
        # 3 points sweeping towards 0 V: 40 mV, 20 mV, 1 mV.
        # Ideal Norton source with Isc = 2.0 A, R = 10 Ohm.
        schedule = make_schedule([0.04, 0.02, 0.001], [[0.5], [1.5], [2.5]], period=1.0)
        times = [i * 0.25 for i in range(13)]
        volts = [0.04] * 4 + [0.02] * 4 + [0.001] * 5
        limits = {"isc_a": {"absolute": 0.001, "relative": 0.0}, "isc_extrapolation": True}
        data = trace(times, volts)

        result = evaluate_trace(experiment(limits), condition(), schedule, data)
        self.assertEqual("PASS", result["status"])

        isc = next(m for m in result["metrics"] if m["id"] == "isc_a")
        self.assertEqual("PASS", isc["status"])
        self.assertAlmostEqual(2.0, isc["measured_isc_a"], places=5)
        self.assertAlmostEqual(2.0, isc["truth_isc_a"], places=5)
        self.assertAlmostEqual(2.0, isc["analytic_isc_a"], places=5)
        self.assertAlmostEqual(0.001, isc["extrapolation_distance_v"], places=5)
        self.assertAlmostEqual(0.001, isc["final_terminal_voltage_v"], places=5)
        self.assertAlmostEqual(0.0, isc["fit_rmse_a"], places=6)
        self.assertAlmostEqual(0.0, isc["fit_max_residual_a"], places=6)
        self.assertAlmostEqual(0.0, isc["uncertainty_se_a"], places=6)
        self.assertEqual(3, isc["fit_point_count"])
        self.assertEqual([0, 1, 2], isc["fit_point_indices"])

        companion = next(m for m in result["metrics"] if m["id"] == "isc_final_voltage_v")
        self.assertEqual("PASS", companion["status"])
        self.assertAlmostEqual(0.001, companion["value"], places=5)
        self.assertGreater(companion["margin"], 0.0)

        # Filtering by declared voltage bound: isc_fit_voltage_max_v
        limits_vmax = {"isc_a": {"absolute": 0.001, "relative": 0.0},
                       "isc_fit_voltage_max_v": 0.025}
        result_vmax = evaluate_trace(experiment(limits_vmax), condition(), schedule, data)
        self.assertEqual("PASS", result_vmax["status"])
        isc_vmax = next(m for m in result_vmax["metrics"] if m["id"] == "isc_a")
        self.assertEqual("PASS", isc_vmax["status"])
        self.assertEqual(2, isc_vmax["fit_point_count"])  # only 0.02 and 0.001 are <= 0.025 V
        self.assertEqual([1, 2], isc_vmax["fit_point_indices"])

        # Scatter test: slight residual scatter computes non-zero RMSE and uncertainty SE
        # Norton source current: at 0.04 V -> 1.996 A; at 0.02 V -> 1.998 A; at 0.001 V -> 1.9999 A
        noisy_reported_i = [1.9961] * 4 + [1.9979] * 4 + [1.9999] * 5
        scatter_data = trace(times, volts, reported_current=noisy_reported_i)
        result_scatter = evaluate_trace(experiment(limits), condition(), schedule, scatter_data)
        self.assertEqual("PASS", result_scatter["status"])
        isc_scatter = next(m for m in result_scatter["metrics"] if m["id"] == "isc_a")
        self.assertGreater(isc_scatter["fit_rmse_a"], 0.0)
        self.assertGreater(isc_scatter["uncertainty_se_a"], 0.0)

    def test_isc_extrapolation_fails_on_offset_fault_and_voltage_outside_3mv(self):
        schedule = make_schedule([0.04, 0.02, 0.001], [[0.5], [1.5], [2.5]], period=1.0)
        times = [i * 0.25 for i in range(13)]
        volts = [0.04] * 4 + [0.02] * 4 + [0.001] * 5
        limits = {"isc_a": {"absolute": 0.001, "relative": 0.0}, "isc_extrapolation": True}

        # Fault A: Deliberate current readout offset (+10 mA offset, exceeds 1 mA allowance)
        # Final voltage is 1 mV, within 3 mV companion check.
        fault_i = [2.0 - v / 10.0 + 0.010 for v in volts]
        data_fault_a = trace(times, volts, reported_current=fault_i)
        res_a = evaluate_trace(experiment(limits), condition(), schedule, data_fault_a)
        self.assertEqual("FAIL", res_a["status"])
        isc_a = next(m for m in res_a["metrics"] if m["id"] == "isc_a")
        self.assertEqual("FAIL", isc_a["status"])
        self.assertAlmostEqual(2.010, isc_a["measured_isc_a"], places=4)
        self.assertLess(isc_a["margin"], 0.0)
        companion_a = next(m for m in res_a["metrics"] if m["id"] == "isc_final_voltage_v")
        self.assertEqual("PASS", companion_a["status"])

        # Fault B: Terminal voltage exceeds +3 mV (e.g. 4.5 mV)
        volts_high = [0.04] * 4 + [0.02] * 4 + [0.0045] * 5
        data_fault_b = trace(times, volts_high)
        res_b = evaluate_trace(experiment(limits), condition(), schedule, data_fault_b)
        self.assertEqual("FAIL", res_b["status"])
        isc_b = next(m for m in res_b["metrics"] if m["id"] == "isc_a")
        self.assertEqual("FAIL", isc_b["status"])
        companion_b = next(m for m in res_b["metrics"] if m["id"] == "isc_final_voltage_v")
        self.assertEqual("FAIL", companion_b["status"])
        self.assertAlmostEqual(0.0045, companion_b["value"], places=5)
        self.assertLess(companion_b["margin"], 0.0)

        # Fault C: Terminal voltage is negative (< 0 mV, e.g. -0.5 mV)
        volts_neg = [0.04] * 4 + [0.02] * 4 + [-0.0005] * 5
        data_fault_c = trace(times, volts_neg)
        res_c = evaluate_trace(experiment(limits), condition(), schedule, data_fault_c)
        self.assertEqual("FAIL", res_c["status"])
        isc_c = next(m for m in res_c["metrics"] if m["id"] == "isc_a")
        self.assertEqual("FAIL", isc_c["status"])
        companion_c = next(m for m in res_c["metrics"] if m["id"] == "isc_final_voltage_v")
        self.assertEqual("FAIL", companion_c["status"])
        self.assertAlmostEqual(-0.0005, companion_c["value"], places=5)
        self.assertLess(companion_c["margin"], 0.0)

    def test_isc_extrapolation_invalid_on_too_few_points_non_monotonic_excessive_distance_or_capacitance(self):
        limits = {"isc_a": {"absolute": 0.001, "relative": 0.0}, "isc_extrapolation": True}

        # Case 1: Too short curve (1 point)
        sched_1 = make_schedule([0.001], [[0.5]])
        t_1 = [0, 0.25, 0.5, 0.75, 1.0]
        res_1 = evaluate_trace(experiment(limits), condition(), sched_1, trace(t_1, [0.001] * 5))
        self.assertEqual("INVALID", res_1["status"])
        self.assertEqual("INVALID", next(m for m in res_1["metrics"] if m["id"] == "isc_a")["status"])

        # Case 2: 2 points when 3 points requested / default k=3
        sched_2 = make_schedule([0.02, 0.001], [[0.5], [1.5]])
        t_2 = [i * 0.25 for i in range(9)]
        res_2 = evaluate_trace(experiment(limits), condition(), sched_2, trace(t_2, [0.02] * 4 + [0.001] * 5))
        self.assertEqual("INVALID", res_2["status"])
        self.assertEqual("INVALID", next(m for m in res_2["metrics"] if m["id"] == "isc_a")["status"])

        # Case 3: Non-monotonic schedule voltages (0.01 -> 0.04 -> 0.001)
        sched_nm_v = make_schedule([0.01, 0.04, 0.001], [[0.5], [1.5], [2.5]])
        t_3 = [i * 0.25 for i in range(13)]
        v_nm = [0.01] * 4 + [0.04] * 4 + [0.001] * 5
        res_3 = evaluate_trace(experiment(limits), condition(), sched_nm_v, trace(t_3, v_nm))
        self.assertEqual("INVALID", res_3["status"])
        self.assertEqual("INVALID", next(m for m in res_3["metrics"] if m["id"] == "isc_a")["status"])

        # Case 4: Non-monotonic IV curve (current increases with voltage)
        sched_4 = make_schedule([0.04, 0.02, 0.001], [[0.5], [1.5], [2.5]])
        v_4 = [0.04] * 4 + [0.02] * 4 + [0.001] * 5
        # Current at 0.02 V drops to 1.980 A then rises to 1.999 A at 0.001 V
        i_nm = [1.996] * 4 + [1.980] * 4 + [1.999] * 5
        res_4 = evaluate_trace(experiment(limits), condition(), sched_4, trace(t_3, v_4, reported_current=i_nm))
        self.assertEqual("INVALID", res_4["status"])
        self.assertEqual("INVALID", next(m for m in res_4["metrics"] if m["id"] == "isc_a")["status"])

        # Case 5: Excessive extrapolation distance (nearest point is 20 mV > declared max 10 mV)
        limits_dist = {"isc_a": {"absolute": 0.001, "relative": 0.0},
                       "isc_extrapolation": True,
                       "isc_extrapolation_distance_max_v": 0.010}
        sched_dist = make_schedule([0.05, 0.03, 0.02], [[0.5], [1.5], [2.5]])
        v_dist = [0.05] * 4 + [0.03] * 4 + [0.02] * 5
        res_5 = evaluate_trace(experiment(limits_dist), condition(), sched_dist, trace(t_3, v_dist))
        self.assertEqual("INVALID", res_5["status"])
        self.assertEqual("INVALID", next(m for m in res_5["metrics"] if m["id"] == "isc_a")["status"])

        # Case 6: Nonzero source capacitance
        sched_good = make_schedule([0.04, 0.02, 0.001], [[0.5], [1.5], [2.5]])
        res_6 = evaluate_trace(experiment(limits, capacitance=10e-9), condition(), sched_good, trace(t_3, v_4))
        self.assertEqual("INVALID", res_6["status"])
        self.assertEqual("INVALID", next(m for m in res_6["metrics"] if m["id"] == "isc_a")["status"])


if __name__ == "__main__":
    unittest.main()


