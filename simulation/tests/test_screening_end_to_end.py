"""End-to-end analytical and known-fault checks for screening fixtures."""
from __future__ import annotations

import json
import math
from pathlib import Path
import shutil
import tempfile
import unittest

from simulation.pvtracer_sim.measurements import _read_wrdata
from simulation.pvtracer_sim.screening.engine import run_experiment


SIMULATION_ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = SIMULATION_ROOT / "screening" / "experiments"


def fixture(name: str) -> dict:
    return json.loads((EXPERIMENTS / name).read_text(encoding="utf-8"))


def metric(entry: dict, metric_id: str) -> dict:
    matches = [item for item in entry["screening_result"]["metrics"] if item["id"] == metric_id]
    if len(matches) != 1:
        raise AssertionError(f"expected exactly one {metric_id} metric, found {len(matches)}")
    return matches[0]


def slow_reference(time_s: float) -> float:
    """Independent exact RC solution for slow_settling's two finite ramps."""
    previous_time, previous_input, output = 0.0, 0.0, 0.0
    tau = 0.2
    for segment_end, segment_input in [(0.2, 0.0), (0.3, -0.5),
                                       (1.7, -0.5), (1.8, 0.5), (3.2, 0.5)]:
        slope = (segment_input - previous_input) / (segment_end - previous_time)
        elapsed = min(time_s, segment_end) - previous_time
        output = (previous_input + slope * elapsed - slope * tau
                  + (output - previous_input + slope * tau) * math.exp(-elapsed / tau))
        if time_s <= segment_end:
            return output
        previous_time, previous_input = segment_end, segment_input
    raise AssertionError("reference requested beyond its defined horizon")


@unittest.skipUnless(shutil.which("ngspice"), "ngspice not installed")
class ScreeningEndToEndTests(unittest.TestCase):
    def run_fixture(self, filename: str) -> dict:
        output = tempfile.TemporaryDirectory()
        self.addCleanup(output.cleanup)
        return run_experiment(fixture(filename), output_root=Path(output.name) / "runs",
                              simulation_root=SIMULATION_ROOT, timeout_s=20)

    def test_ideal_reference_matches_static_norton_endpoints(self) -> None:
        result = self.run_fixture("ideal_reference.json")
        self.assertEqual(result["status"], "PASS", result["reasons"])
        entry = result["conditions"][0]
        isc = metric(entry, "isc_a")
        power = metric(entry, "sampled_pmax_w")
        self.assertAlmostEqual(isc["measured_isc_a"], 0.003, delta=1e-8)
        self.assertAlmostEqual(isc["truth_isc_a"], 0.003, delta=1e-8)
        self.assertAlmostEqual(power["analytic_continuous_pmax_w"], 0.0009, delta=1e-12)
        self.assertAlmostEqual(power["truth_sampled_pmax_w"], 0.0005, delta=1e-8)
        self.assertNotAlmostEqual(power["truth_sampled_pmax_w"], power["analytic_continuous_pmax_w"], delta=1e-5)

    def test_full_curve_reconstructs_all_sixty_four_acquisition_points(self) -> None:
        mapping = fixture("standard_curve_screen.json")
        mapping["conditions"] = [mapping["conditions"][0]]
        with tempfile.TemporaryDirectory() as directory:
            result = run_experiment(mapping, directory)
            self.assertEqual("PASS", result["status"], result["reasons"])
            samples = result["conditions"][0]["screening_result"]["samples"]
            self.assertEqual(60, len(samples))
            self.assertTrue(all(len(sample["sample_times_s"]) == 4 for sample in samples))
            self.assertAlmostEqual(0.0, samples[-2]["scheduled_command_v"])
            self.assertAlmostEqual(-0.01, samples[-1]["scheduled_command_v"])

    def test_temperature_coefficients_and_settling_matrix_are_observed(self) -> None:
        result = self.run_fixture("environment_matrix.json")
        self.assertEqual(result["status"], "PASS", result["reasons"])
        entries = {entry["id"]: entry for entry in result["conditions"]}
        self.assertEqual(set(entries), {"cold_fast", "room_slow", "hot_fast"})
        cold = metric(entries["cold_fast"], "voltage_readout_v")["value"]
        room = metric(entries["room_slow"], "voltage_readout_v")["value"]
        hot = metric(entries["hot_fast"], "voltage_readout_v")["value"]
        self.assertAlmostEqual(cold, 0.008, delta=2e-5)
        self.assertAlmostEqual(room, 0.0, delta=2e-5)
        self.assertAlmostEqual(hot, 0.008, delta=2e-5)
        self.assertLess(metric(entries["cold_fast"], "voltage_readout_v")["worst_error"]["signed"], 0)
        self.assertGreater(metric(entries["hot_fast"], "voltage_readout_v")["worst_error"]["signed"], 0)
        cold_i = metric(entries["cold_fast"], "current_readout_a")
        hot_i = metric(entries["hot_fast"], "current_readout_a")
        self.assertAlmostEqual(cold_i["value"], 0.00008, delta=2e-6)
        self.assertAlmostEqual(hot_i["value"], 0.00008, delta=2e-6)
        self.assertLess(cold_i["worst_error"]["signed"], 0)
        self.assertGreater(hot_i["worst_error"]["signed"], 0)
        self.assertNotEqual(entries["cold_fast"]["condition"]["settle_s"], entries["room_slow"]["condition"]["settle_s"])

    def test_known_positive_offsets_fail_with_signed_finite_errors(self) -> None:
        result = self.run_fixture("known_offset_failure.json")
        self.assertEqual(result["status"], "FAIL", result["reasons"])
        entry = result["conditions"][0]
        voltage = metric(entry, "voltage_readout_v")
        current = metric(entry, "current_readout_a")
        command = metric(entry, "command_v")
        self.assertEqual(voltage["status"], "FAIL")
        self.assertEqual(current["status"], "FAIL")
        self.assertEqual(command["status"], "FAIL")
        self.assertAlmostEqual(voltage["maximum_absolute_error"], 0.02, delta=1e-8)
        self.assertAlmostEqual(current["maximum_absolute_error"], 0.0005, delta=1e-8)
        self.assertAlmostEqual(command["worst_error"]["signed"], 0.08, delta=1e-8)

    def test_slow_actuator_has_tau_scale_settling_and_sample_response(self) -> None:
        result = self.run_fixture("slow_settling.json")
        entries = {entry["id"]: entry for entry in result["conditions"]}
        short = entries["short_settle"]
        long = entries["long_settle"]
        short_error = metric(short, "command_v")["value"]
        long_error = metric(long, "command_v")["value"]
        self.assertGreater(short_error, long_error + 0.5)
        for entry in entries.values():
            for sample in entry["screening_result"]["samples"]:
                at = sample["sample_times_s"][0]
                self.assertAlmostEqual(slow_reference(at), sample["truth_voltage_v"], delta=0.001)
        short_settling = [m for m in short["screening_result"]["metrics"] if m["id"] == "settling_s"]
        self.assertTrue(short_settling)
        self.assertGreater(short_settling[0]["value"], 0.3)
        self.assertEqual(result["status"], "FAIL")
        self.assertIn("settling_s", {m["id"] for m in short["screening_result"]["metrics"]})

    def test_compliance_fixture_fails_at_requested_extremes(self) -> None:
        result = self.run_fixture("compliance_failure.json")
        self.assertEqual(result["status"], "FAIL", result["reasons"])
        entry = result["conditions"][0]
        command = metric(entry, "command_v")
        self.assertEqual(command["status"], "FAIL")
        self.assertGreater(command["maximum_absolute_error"], 0.49)
        self.assertAlmostEqual(command["worst_error"]["signed"], 0.5, delta=1e-8)

    def test_capacitor_contributes_negative_c_dv_dt_to_terminal_truth(self) -> None:
        result = self.run_fixture("capacitive_transient.json")
        self.assertEqual(result["status"], "PASS", result["reasons"])
        entry = result["conditions"][0]
        self.assertNotIn("isc_a", {m["id"] for m in entry["screening_result"]["metrics"]})
        data, scale = _read_wrdata(Path(result["run_dir"]) / entry["trace_file"])
        self.assertEqual(scale, "time")
        source = fixture("capacitive_transient.json")["source"]
        transient_terms = []
        for time_s, terminal_v, terminal_i in zip(data["time"], data["truth_v"], data["truth_i"]):
            if 0.23 <= time_s <= 0.28:
                equilibrium_i = source["isc_a"] - terminal_v / source["resistance_ohm"]
                transient_terms.append(terminal_i - equilibrium_i)
        self.assertGreater(len(transient_terms), 2)
        for transient_current in transient_terms:
            self.assertAlmostEqual(transient_current, -0.01, delta=2e-8)

    def test_existing_channel_run_keeps_truth_and_reported_readout_evidence(self) -> None:
        result = self.run_fixture("pvtracer_perovskite.json")
        self.assertIn(result["status"], {"PASS", "FAIL", "INVALID"})
        self.assertEqual(result["qualification_status"], "NOT_ASSESSED")
        self.assertEqual(len(result["conditions"]), 1)
        entry = result["conditions"][0]
        self.assertIn("simulation_result", entry)
        if entry.get("trace_file"):
            trace = Path(result["run_dir"]) / entry["trace_file"]
            self.assertTrue(trace.is_file())
            if entry["screening_result"]["status"] != "INVALID":
                self.assertTrue(entry["screening_result"]["samples"])
                sample = entry["screening_result"]["samples"][0]
                # The report preserves independent terminal truth and DUT readout
                # even if their observed error is zero for this operating point.
                self.assertIn("truth_current_a", sample)
                self.assertIn("reported_current_a", sample)
                self.assertTrue(any(abs(s["current_error_a"]) > 0 for s in entry["screening_result"]["samples"]))
        self.assertTrue((Path(result["run_dir"]) / "evidence_manifest.json").is_file())
        self.assertTrue((Path(result["run_dir"]) / "screening.json").is_file())


if __name__ == "__main__":
    unittest.main()
