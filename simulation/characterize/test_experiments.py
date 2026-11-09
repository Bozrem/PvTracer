"""Exercise the same simulator path as circuit development with known references."""

import contextlib
import csv
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from simulation.characterize.circuit import load_circuit
from simulation.characterize.cli import main
from simulation.characterize.experiments import calibrate, run_experiment
from simulation.characterize.scenarios import nominal

REFERENCES = Path(__file__).resolve().parent / "references"


@unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
class ReferenceExperiments(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.conditions = nominal("perovskite")

    def characterize(self, reference, experiment, **kwargs):
        circuit = load_circuit(REFERENCES / f"{reference}.json")
        result = run_experiment(circuit, experiment, self.conditions,
                                self.root / f"{reference}-{experiment}", **kwargs)
        self.assertNotIn("unavailable", result, result.get("unavailable"))
        return result

    def test_working_sweep_reports_independent_terminal_truth(self):
        result = self.characterize("ideal", "sweep")
        points = result["points"]
        self.assertEqual(len(points), 60)
        self.assertTrue(all(len(p["sample_times_s"]) == 4 for p in points))
        endpoint = points[-1]
        self.assertEqual(endpoint["command_v"], 0)
        self.assertLess(abs(endpoint["tracking_error_v"]), 0.001)
        # Steady current near short circuit is about 3 mA for this fixture.
        self.assertAlmostEqual(endpoint["terminal_i"], 0.003, delta=10e-6)
        self.assertLess(result["errors"]["voltage_error_v"]["max_abs"]["value"], 1e-8)
        self.assertLess(result["errors"]["current_error_a"]["max_abs"]["value"], 1e-8)

    def test_offsets_are_measured_separately_and_calibration_only_changes_readout(self):
        ideal = self.characterize("ideal", "step")
        faulty = load_circuit(REFERENCES / "offset.json")
        calibration = calibrate(faulty, self.conditions, self.root / "calibration")
        offset = self.characterize("offset", "step", calibration=calibration)
        signals = offset["transient"]["signals"]
        clean = ideal["transient"]["signals"]
        corrected = offset["calibrated_transient"]["signals"]
        self.assertAlmostEqual(signals["voltage_error_v"]["late_mean"], 0.010, delta=1e-6)
        self.assertAlmostEqual(signals["current_error_a"]["late_mean"], 400e-6, delta=1e-8)
        self.assertAlmostEqual(signals["tracking_error_v"]["late_mean"] -
                               clean["tracking_error_v"]["late_mean"], 0.005, delta=1e-4)
        self.assertAlmostEqual(corrected["voltage_error_v"]["late_mean"], 0, delta=1e-6)
        self.assertAlmostEqual(corrected["current_error_a"]["late_mean"], 0, delta=1e-8)
        self.assertEqual(corrected["tracking_error_v"], signals["tracking_error_v"])

    def test_ringing_is_visible_in_full_waveform_even_with_accurate_readout(self):
        ideal = self.characterize("ideal", "step")["transient"]
        ringing = self.characterize("ringing", "step")["transient"]
        self.assertGreater(ringing["signals"]["terminal_v"]["max"] -
                           ideal["signals"]["terminal_v"]["max"], 0.010)
        self.assertGreater(ringing["delay_errors"][0.001]["tracking_error_v"]["max_abs"],
                           0.010)
        self.assertLess(ringing["signals"]["voltage_error_v"]["max_abs"], 1e-8)

    def test_cli_runs_same_seed_schedule_at_each_temperature(self):
        with contextlib.redirect_stdout(io.StringIO()):
            status = main([str(REFERENCES / "offset.json"), "sweep", "--output",
                           str(self.root), "--temperature", "27", "--temperature",
                           "60", "--seed", "42", "--jitter", "0.2"])
        self.assertEqual(status, 0)  # Measured defects do not cause a process failure.
        run_path, = self.root.glob("*/run.json")
        run = json.loads(run_path.read_text())
        cold, warm = [json.loads((run_path.parent / p).read_text()) for p in run["cases"]]
        self.assertEqual(cold["point_updates_s"], warm["point_updates_s"])
        with (run_path.parent / "delays.csv").open(newline="") as stream:
            temperatures = {float(row["temperature_c"]) for row in csv.DictReader(stream)}
        self.assertEqual(temperatures, {27, 60})
