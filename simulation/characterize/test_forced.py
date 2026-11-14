"""Checks for independent reference calibration and missing operating points."""
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from simulation.characterize.forced import calibrate_forced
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
            result = calibrate_forced(circuit, nominal("perovskite"), Path(directory))
        self.assertAlmostEqual(result["voltage"]["offset"], -.010, places=6)
        self.assertAlmostEqual(result["current"]["offset"], -.0004, places=6)
        self.assertAlmostEqual(result["command"]["offset"], -.0050175, places=6)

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
