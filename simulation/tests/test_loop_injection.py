"""Cross-check SPICE injection and Python metrics against an analytical circuit."""
import math
from pathlib import Path
import shutil
import tempfile
import unittest

from simulation.pvtracer_sim.runner import run_case


@unittest.skipUnless(shutil.which("ngspice"), "ngspice not installed")
class LoopInjectionTests(unittest.TestCase):
    def test_return_sign_and_source_orientation_against_analytic_two_pole_loop(self):
        # |100 / ((1+j*f/10)*(1+j*f/1000))| = 1.
        lo, hi = 1.0, 1e4
        for _ in range(100):
            frequency = (lo + hi)/2
            gain = 100/math.sqrt((1+(frequency/10)**2)*(1+(frequency/1000)**2))
            if gain > 1:
                lo = frequency
            else:
                hi = frequency
        expected_cross = (lo+hi)/2
        expected_margin = 180-math.degrees(math.atan(expected_cross/10)+math.atan(expected_cross/1000))
        case = {"schema_version": 1, "id": "injection_reference", "description": "Analytical two-pole loop",
                "deck": "loop_injection.cir", "qualification": False, "requirements": [], "limitations": [],
                "required_outputs": ["loop.dat"], "checks": [
                    {"id": "margin", "kind": "phase_margin", "file": "loop.dat", "real_vector": "real_t",
                     "imag_vector": "imag_t", "operator": "ge", "limit": 0, "unit": "deg"},
                    {"id": "crossover", "kind": "crossover", "file": "loop.dat", "real_vector": "real_t",
                     "imag_vector": "imag_t", "operator": "le", "limit": 1e4, "unit": "Hz"}]}
        with tempfile.TemporaryDirectory() as directory:
            for amplitude in (1, -1):
                case["parameters"] = {"AMPLITUDE": amplitude, "RETURN_SIGN": -1}
                result = run_case(case, simulation_root=Path(__file__).parent/"fixtures", output_root=directory)
                self.assertEqual(result["status"], "PASS", result["reasons"])
                self.assertAlmostEqual(result["metrics"][0]["value"], expected_margin, delta=0.05)
                self.assertAlmostEqual(result["metrics"][1]["value"], expected_cross, delta=0.2)
            case["parameters"] = {"AMPLITUDE": 1, "RETURN_SIGN": 1}
            result = run_case(case, simulation_root=Path(__file__).parent/"fixtures", output_root=directory)
            self.assertEqual(result["status"], "INVALID", "Wrong return sign must not establish stability")


if __name__ == "__main__":
    unittest.main()
