"""Behavioral verdicts and archived evidence must remain independent of live DUTs."""
import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from simulation.pvtracer_sim.cli import main
from simulation.pvtracer_sim.screening.cli import _load_json
from simulation.pvtracer_sim.screening.engine import run_experiment, reevaluate, summarize_conditions


def experiment():
    return {
        "schema_version": 1, "id": "engine_reference", "adapter": "ideal",
        "source": {"isc_a": 0.003, "resistance_ohm": 400},
        "protocol": {"initial_voltage_v": 0.2, "commands_v": [0.6, 0.02, -0.01],
                     "precondition_s": 0.001, "point_period_s": 0.002,
                     "transition_s": 0.00001, "sample_offsets_s": [0, 0.0001]},
        "conditions": [{"id": "nominal", "temperature_c": 25, "supply_v": 3.3,
                        "settle_s": 0.001, "max_timestep_s": 0.00001}],
        "limits": {"voltage_readout_v": {"absolute": 1e-8, "relative": 0},
                   "current_readout_a": {"absolute": 1e-9, "relative": 0},
                   "command_v": {"absolute": 1e-8, "relative": 0},
                   "isc_a": {"absolute": 1e-9, "relative": 0}},
    }


class ScreeningEngineTests(unittest.TestCase):
    def test_summary_does_not_confuse_worst_error_and_worst_margin(self):
        conditions = [{"id": name, "screening_result": {"metrics": [{
            "id": "voltage_readout_v", "unit": "V", "value": error,
            "maximum_absolute_error": error, "limit": error + margin,
            "margin": margin, "status": "PASS" if margin >= 0 else "FAIL"}]}}
            for name, error, margin in [("large", 0.1, 0.2), ("tight", 0.01, -0.001)]]
        summary = summarize_conditions(conditions)["voltage_readout_v"]
        self.assertEqual("large", summary["maximum_error_condition"])
        self.assertEqual("tight", summary["worst_margin_condition"])
        self.assertEqual(["tight"], summary["failed_conditions"])

    def test_invalid_schema_is_persisted_without_running_simulator(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "simulation.pvtracer_sim.screening.engine.run_case", side_effect=AssertionError("must not run")
        ):
            result = run_experiment({"id": "bad", "schema_version": 99}, directory)
            self.assertEqual("INVALID", result["status"])
            self.assertTrue((Path(result["run_dir"]) / "screening.json").is_file())

    def test_duplicate_json_keys_and_invalid_cli_selection_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"id":"a","id":"b"}')
            with self.assertRaisesRegex(ValueError, "duplicate JSON"):
                _load_json(path)
        self.assertEqual(2, main(["screen", "run", "nonexistent_screening_experiment"]))
        self.assertEqual(2, main(["screen", "run"]))

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice not installed")
    def test_reevaluation_uses_archived_evidence_and_rejects_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "submitted.json"
            mapping = experiment()
            source.write_text(json.dumps(mapping, separators=(",", ":")))
            result = run_experiment(mapping, root / "runs", source_path=source)
            self.assertEqual("PASS", result["status"], result["reasons"])
            archive = Path(result["run_dir"])
            self.assertNotEqual(result["source"]["sha256"], result["normalized_experiment_sha256"])
            source.unlink()
            with patch("simulation.pvtracer_sim.screening.adapters.render_deck", side_effect=AssertionError("no live adapter")), patch(
                "simulation.pvtracer_sim.screening.engine.run_case", side_effect=AssertionError("no simulator")
            ):
                rechecked = reevaluate(archive, root / "rechecks")
            self.assertEqual("PASS", rechecked["status"], rechecked["reasons"])
            self.assertEqual("archived-waveform-reevaluation", rechecked["mode"])
            trace = archive / result["conditions"][0]["trace_file"]
            trace.write_text(trace.read_text().replace("0.003", "0.004"))
            # Always mutate, even if ngspice used an alternate exponent spelling.
            with trace.open("a") as stream:
                stream.write("\n")
            tampered = reevaluate(archive, root / "rechecks")
            self.assertEqual("INVALID", tampered["status"])
            self.assertTrue(any("hash mismatch" in reason for reason in tampered["reasons"]))

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice not installed")
    def test_finite_behavior_failure_is_not_a_simulator_or_meta_test_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            mapping = experiment()
            mapping["adapter"] = "offset"
            mapping["adapter_parameters"] = {"current_offset_a": 0.00002}
            result = run_experiment(mapping, directory)
            self.assertEqual("FAIL", result["status"], result["reasons"])
            entry = result["conditions"][0]
            self.assertEqual("PASS", entry["simulation_result"]["status"])
            self.assertEqual("FAIL", entry["screening_result"]["status"])
            self.assertNotIn("expected_status", entry["screening_result"])
            metric = next(m for m in entry["screening_result"]["metrics"] if m["id"] == "current_readout_a")
            self.assertAlmostEqual(0.00002, metric["maximum_absolute_error"], delta=1e-12)


if __name__ == "__main__":
    unittest.main()
