"""Deterministic verified archive tests; Matplotlib is only needed for rendering."""
from __future__ import annotations

import argparse
import builtins
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

from simulation.pvtracer_sim.screening import engine
from simulation.pvtracer_sim.screening.cli import execute as execute_screening
from simulation.pvtracer_sim.screening.contracts import normalize_experiment
from simulation.pvtracer_sim.screening.plotting import norton_current_a, plot_archive, prepare_plot_data
from simulation.pvtracer_sim.screening.protocol import build_schedule


def _experiment(condition_ids: list[str], *, capacitance_f: float = 0) -> dict:
    return {
        "schema_version": 1,
        "id": "plot_fixture",
        "adapter": "offset",
        "description": "Small deterministic plotting archive",
        "source": {"isc_a": .003, "resistance_ohm": 400, "capacitance_f": capacitance_f},
        "protocol": {
            "initial_voltage_v": 0,
            "commands_v": [-.4, .6],
            "precondition_s": .2,
            "point_period_s": 1,
            "transition_s": .1,
            "sample_offsets_s": [.1, .2],
        },
        "conditions": [{
            "id": condition_id,
            "temperature_c": 25,
            "supply_v": 3.3,
            "settle_s": .2,
            "max_timestep_s": .01,
            "parameters": {},
        } for condition_id in condition_ids],
        "limits": {
            "voltage_readout_v": {"absolute": .001, "relative": .01},
            "current_readout_a": {"absolute": .00001, "relative": .01},
            "command_v": {"absolute": .02, "relative": 0},
        },
        "adapter_parameters": {"voltage_offset_v": .02, "current_offset_a": .0005},
    }


def _sample(experiment: dict, schedule_point: dict) -> dict:
    truth_v = schedule_point["command_v"]
    truth_i = experiment["source"]["isc_a"] - truth_v / experiment["source"]["resistance_ohm"]
    # Two identical acquisitions make the paired means transparent and finite.
    raw_truth_v = [truth_v, truth_v]
    raw_reported_v = [truth_v + .02, truth_v + .02]
    raw_truth_i = [truth_i, truth_i]
    raw_reported_i = [truth_i + .0005, truth_i + .0005]
    return {
        "point_index": schedule_point["index"],
        "sample_times_s": schedule_point["sample_times_s"],
        "truth_voltage_raw_v": raw_truth_v,
        "reported_voltage_raw_v": raw_reported_v,
        "truth_current_raw_a": raw_truth_i,
        "reported_current_raw_a": raw_reported_i,
        "truth_voltage_v": sum(raw_truth_v) / 2,
        "reported_voltage_v": sum(raw_reported_v) / 2,
        "truth_current_a": sum(raw_truth_i) / 2,
        "reported_current_a": sum(raw_reported_i) / 2,
        "voltage_error_v": .02,
        "current_error_a": .0005,
    }


def _make_archive(root: Path, condition_ids: list[str] = ["room"], *,
                  capacitance_f: float = 0, invalid_ids: set[str] | None = None,
                  command_count: int = 2) -> Path:
    """Write a tiny self-consistent archive using the production manifest helper."""
    invalid_ids = invalid_ids or set()
    raw = _experiment(condition_ids, capacitance_f=capacitance_f)
    if command_count != 2:
        raw["protocol"]["commands_v"] = [(-.5 + i * .02) for i in range(command_count)]
    experiment = normalize_experiment(raw)
    root.mkdir(parents=True, exist_ok=False)
    root = root.resolve()
    (root / "submitted_experiment.json").write_text(json.dumps(raw, indent=2) + "\n")
    (root / "experiment.json").write_text(json.dumps(experiment, indent=2) + "\n")
    (root / "adapter.json").write_text(json.dumps({"id": "offset", "description": "fixture"}, indent=2) + "\n")
    entries = []
    for condition in experiment["conditions"]:
        cid = condition["id"]
        entry = {"id": cid, "condition": condition, "status": "INVALID" if cid in invalid_ids else "FAIL",
                 "screening_result": {"status": "INVALID" if cid in invalid_ids else "FAIL",
                                       "metrics": [], "samples": [], "reasons": []}}
        if cid in invalid_ids:
            entry["simulation_result"] = {"status": "FAIL", "reasons": ["fixture trace unavailable"]}
        else:
            schedule = build_schedule(experiment, condition)
            schedule_path = root / "conditions" / cid / "schedule.json"
            schedule_path.parent.mkdir(parents=True)
            schedule_path.write_text(json.dumps(schedule, indent=2) + "\n")
            trace_path = root / "conditions" / cid / "trace.dat"
            trace_path.write_text("verified fixture waveform placeholder\n")
            entry["simulation_result"] = {"status": "PASS"}
            entry["schedule_file"] = schedule_path.relative_to(root).as_posix()
            entry["trace_file"] = trace_path.relative_to(root).as_posix()
            entry["screening_result"]["samples"] = [_sample(experiment, point) for point in schedule["points"]]
        entries.append(entry)
    report = {"schema_version": 1, "experiment_id": experiment["id"],
              "status": "INVALID" if invalid_ids else "FAIL",
              "adapter": {"id": "offset", "description": "fixture"},
              "conditions": entries, "summary": {}, "reasons": []}
    (root / "screening.json").write_text(json.dumps(report, indent=2) + "\n")
    engine._archive(root)
    return root


class ScreeningPlotDataTests(unittest.TestCase):
    def archive(self, temporary: str, *args, **kwargs) -> Path:
        return _make_archive(Path(temporary) / "archive", *args, **kwargs)

    def test_known_offset_pairs_and_residuals(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = prepare_plot_data(self.archive(temporary) / "screening.json")
        entry = data["conditions"][0]
        self.assertEqual(entry["status"], "FAIL")
        self.assertEqual(len(entry["samples"]), 2)
        for i, sample in enumerate(entry["samples"]):
            self.assertEqual(sample["point_index"], i)
            self.assertAlmostEqual(sample["reported_voltage_v"] - sample["truth_voltage_v"], .02)
            self.assertAlmostEqual(sample["reported_current_a"] - sample["truth_current_a"], .0005)
            self.assertAlmostEqual(sample["voltage_error_v"], .02)
            self.assertAlmostEqual(sample["current_error_a"], .0005)

    def test_60_point_curve_keeps_acquisition_order(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.archive(temporary, command_count=60)
            data = prepare_plot_data(archive)
        samples = data["conditions"][0]["samples"]
        self.assertEqual(len(samples), 60)
        self.assertEqual([s["point_index"] for s in samples], list(range(60)))

    def test_capacitive_archive_remains_plottable(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = prepare_plot_data(self.archive(temporary, capacitance_f=.001))
        self.assertEqual(data["experiment"]["source"]["capacitance_f"], .001)
        self.assertTrue(data["conditions"][0]["usable"])

    def test_analytical_norton_source_formula(self):
        source = {"isc_a": .003, "resistance_ohm": 400}
        self.assertAlmostEqual(norton_current_a(source, 0), .003)
        self.assertAlmostEqual(norton_current_a(source, 1), .0005)

    def test_condition_filter_and_unknown_id(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.archive(temporary, ["cold", "hot"])
            selected = prepare_plot_data(archive, ["hot"])
            self.assertEqual([item["id"] for item in selected["conditions"]], ["hot"])
            with self.assertRaisesRegex(ValueError, "unknown condition"):
                prepare_plot_data(archive, ["missing"])

    def test_all_invalid_conditions_fail_with_reason(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.archive(temporary, invalid_ids={"room"})
            with self.assertRaisesRegex(ValueError, "no plottable evidence.*room"):
                prepare_plot_data(archive)

    def test_empty_invalid_condition_is_skipped_while_valid_plot_remains(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.archive(temporary, ["room", "empty_invalid"], invalid_ids={"empty_invalid"})
            data = prepare_plot_data(archive)
            self.assertEqual([entry["id"] for entry in data["conditions"] if entry["usable"]], ["room"])
            self.assertEqual(data["skipped"][0]["id"], "empty_invalid")
            with self.assertRaisesRegex(ValueError, "no plottable evidence.*empty_invalid"):
                prepare_plot_data(archive, ["empty_invalid"])

    def test_tampered_archive_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.archive(temporary)
            report = archive / "screening.json"
            report.write_text(report.read_text() + " ")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                prepare_plot_data(archive)

    def test_data_preparation_does_not_require_matplotlib(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = prepare_plot_data(self.archive(temporary))
        self.assertEqual(data["conditions"][0]["samples"][0]["sample_count"], 2)

    def test_output_inside_archive_or_existing_destination_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.archive(temporary)
            with self.assertRaisesRegex(ValueError, "inside the evidence archive"):
                plot_archive(archive, output_root=archive / "plots", format="png")
            existing = Path(temporary) / "plots"
            existing.mkdir()
            with self.assertRaisesRegex(ValueError, "already exists"):
                plot_archive(archive, output_root=existing, format="png")

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Matplotlib plotting extra is not installed")
    def test_rendering_writes_pair_of_images_and_index(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.archive(temporary)
            output = Path(temporary) / "rendered"
            result = plot_archive(archive, output_root=output, format="both")
            self.assertEqual(set(result["files"]), {"room.png", "room.svg"})
            self.assertGreater((output / "room.png").stat().st_size, 1000)
            svg = (output / "room.svg").read_text()
            self.assertIn("Analytical Norton source", svg)
            index = json.loads((output / "index.json").read_text())
            self.assertEqual(index["conditions"][0]["status"], "FAIL")
            self.assertTrue(index["source_archive_sha256"])

    def test_missing_optional_dependency_has_install_hint(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.archive(temporary)
            original_import = builtins.__import__
            def without_matplotlib(name, *args, **kwargs):
                if name == "matplotlib" or name.startswith("matplotlib."):
                    raise ImportError("simulated missing optional dependency")
                return original_import(name, *args, **kwargs)
            builtins.__import__ = without_matplotlib
            try:
                with self.assertRaisesRegex(RuntimeError, "requirements-plotting.txt"):
                    plot_archive(archive, output_root=Path(temporary) / "rendered", format="png")
            finally:
                builtins.__import__ = original_import

    def test_cli_reports_missing_dependency_without_traceback(self):
        with tempfile.TemporaryDirectory() as temporary:
            archive = self.archive(temporary)
            args = argparse.Namespace(screen_command="plot", run_dir=archive, conditions=[], output=None, format="png")
            error = io.StringIO()
            original_import = builtins.__import__
            def without_matplotlib(name, *args, **kwargs):
                if name == "matplotlib" or name.startswith("matplotlib."):
                    raise ImportError("simulated missing optional dependency")
                return original_import(name, *args, **kwargs)
            builtins.__import__ = without_matplotlib
            try:
                with contextlib.redirect_stderr(error):
                    result = execute_screening(args)
            finally:
                builtins.__import__ = original_import
            self.assertEqual(result, 2)
            self.assertIn("requirements-plotting.txt", error.getvalue())
            self.assertNotIn("Traceback", error.getvalue())


if __name__ == "__main__":
    unittest.main()
