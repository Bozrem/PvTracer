"""Checks for independent reference calibration and missing operating points."""
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from simulation.characterize.forced import calibrate_forced, range_experiment
from simulation.characterize.scenarios import nominal
from simulation.characterize.circuit import load_circuit


class ForcedCalibrationTests(unittest.TestCase):
    def test_independent_fits_use_measured_reference_and_residual_current(self):
        def sample(circuit, c, directory, commands, current, vfs, forced_voltage=False):
            v = commands[-1]
            i = 2e-6 if forced_voltage else current
            return [{"terminal_v": v, "terminal_i": i, "command_v": v,
                     "readout_v": 2 * v + .01, "readout_i": 2 * i + .00001}]
        with tempfile.TemporaryDirectory() as directory, patch(
                "simulation.characterize.forced._run", side_effect=sample):
            result = calibrate_forced(SimpleNamespace(kind="channel"), nominal("perovskite"), Path(directory))
        self.assertAlmostEqual(result["voltage"]["gain"], .5)
        self.assertAlmostEqual(result["current"]["gain"], .5)
        self.assertAlmostEqual(result["command"]["gain"], 1)
        self.assertEqual(result["reference_points"]["current_zero"]["measurement"]["terminal_i"], 2e-6)

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
    def test_analytical_offset_reference(self):
        circuit = load_circuit(Path(__file__).parent / "references/offset.json")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seq = calibrate_forced(circuit, nominal("perovskite"), root / "seq", jobs=1)
            par = calibrate_forced(circuit, nominal("perovskite"), root / "par", jobs=4)
        for result in (seq, par):
            self.assertAlmostEqual(result["voltage"]["offset"], -.010, places=6)
            self.assertAlmostEqual(result["current"]["offset"], -.0004, places=6)
            self.assertAlmostEqual(result["command"]["offset"], -.0050175, places=6)
        self.assertEqual(seq["voltage"], par["voltage"])
        self.assertEqual(seq["current"], par["current"])
        self.assertEqual(seq["command"], par["command"])

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice unavailable")
    def test_parallel_range_experiment_matches_serial_results(self):
        circuit = load_circuit(Path(__file__).parent / "references/offset.json")
        cond = nominal("perovskite")
        cond = type(cond)(cond.voc_v, cond.isc_a, cond.capacitance_f,
                          precondition_s=0.002, observation_s=0.002, max_step_s=1e-5)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cal = calibrate_forced(circuit, cond, root / "cal", jobs=4)
            seq = range_experiment(circuit, cond, root / "seq", cal, jobs=1)
            par = range_experiment(circuit, cond, root / "par", cal, jobs=4)
        self.assertEqual(len(seq["loads"]), 5)
        self.assertEqual(seq["loads"], par["loads"])

    def test_saturated_voltage_invalidates_voltage_and_command_calibration(self):
        def sample(circuit, c, directory, commands, current, vfs, forced_voltage=False):
            v = min(commands[-1], .1) if not forced_voltage else commands[-1]
            i = current
            return [{"terminal_v": v, "terminal_i": i, "command_v": commands[-1],
                     "readout_v": v, "readout_i": i}]
        with tempfile.TemporaryDirectory() as directory, patch(
                "simulation.characterize.forced._run", side_effect=sample):
            result = calibrate_forced(SimpleNamespace(kind="channel"), nominal("perovskite"), Path(directory))
        self.assertIn("unavailable", result["voltage"])
        self.assertIn("unavailable", result["command"])
        self.assertIn("unavailable", result["current"])


if __name__ == "__main__":
    unittest.main()
