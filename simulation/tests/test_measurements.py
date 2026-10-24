import math
import tempfile
import unittest
from pathlib import Path

from simulation.pvtracer_sim.measurements import evaluate_case


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def dataset(self, name, contents):
        (self.root / name).write_text(contents, encoding="utf-8")

    def check(self, kind, **fields):
        return {"id": "m", "kind": kind, "file": "wave.dat", "unit": "V",
                "operator": "le", "limit": 10, **fields}

    def evaluate(self, check):
        return evaluate_case({"checks": [check]}, self.root)

    def test_value_delta_and_coverage(self):
        self.dataset("wave.dat", "time v(out)\n0 1\n1 3\n2 5\n")
        result = self.evaluate(self.check("delta", vector="v(out)", at=1.5, baseline_at=0.5,
                                          operator="abs_le", limit=2))
        self.assertEqual("PASS", result["status"])
        self.assertAlmostEqual(2.0, result["metrics"][0]["value"])
        invalid = self.evaluate(self.check("value", vector="v(out)", at=3))
        self.assertEqual("INVALID", invalid["status"])

    def test_range_extrema_interpolate_inclusive_boundaries(self):
        self.dataset("wave.dat", "time v(out)\n0 2\n1 -4\n2 6\n3 0\n")
        lo = self.evaluate(self.check("minimum", vector="v(out)", start=0.5, end=1.5))
        hi = self.evaluate(self.check("maximum", vector="v(out)", start=0.5, end=1.5))
        self.assertEqual(-4, lo["metrics"][0]["value"])
        self.assertEqual(1, hi["metrics"][0]["value"])

    def test_iv_short_circuit_and_unique_open_circuit_crossing(self):
        self.dataset("wave.dat", "voltage current\n0 5\n1 3\n2 1\n3 -1\n4 -2\n")
        isc = self.evaluate(self.check("iv_isc", vector="current"))
        voc = self.evaluate(self.check("iv_voc", vector="current"))
        self.assertEqual(5, isc["metrics"][0]["value"])
        self.assertEqual(2.5, voc["metrics"][0]["value"])
        self.dataset("wave.dat", "voltage current\n0 1\n1 -1\n2 1\n3 -1\n")
        self.assertEqual("INVALID", self.evaluate(self.check("iv_voc", vector="current"))["status"])

    def test_settling_uses_last_ringing_excursion(self):
        self.dataset("wave.dat", "time v(out)\n0 0\n1 2\n2 0.5\n3 1.4\n4 0.9\n5 1.1\n6 1.0\n7 1.0\n")
        result = self.evaluate(self.check("settling", vector="v(out)", target=1, band=0.2,
                                          step_at=0, end=7, limit=5))
        self.assertEqual("PASS", result["status"])
        self.assertAlmostEqual(3.4, result["metrics"][0]["value"])
        # A final out-of-band ring means no settling; the reported lower bound is finite.
        self.dataset("wave.dat", "time v(out)\n0 0\n1 1\n2 1\n3 0\n")
        result = self.evaluate(self.check("settling", vector="v(out)", target=1, band=0.1,
                                          step_at=0, end=3, limit=3))
        self.assertEqual("FAIL", result["status"])
        self.assertEqual(3, result["metrics"][0]["value"])
        self.assertTrue(math.isfinite(result["metrics"][0]["value"]))

    @staticmethod
    def rectangular(magnitude, phase_degrees):
        phase = math.radians(phase_degrees)
        return magnitude * math.cos(phase), magnitude * math.sin(phase)

    def test_phase_margin_and_highest_crossover_for_multiple_crossings(self):
        # Three unity crossings, with the minimum margin at the final crossing.
        mags = [2, 0.5, 2, 0.5]
        phases = [0, -100, -140, -175]
        rows = []
        for frequency, mag, phase in zip((1, 10, 100, 1000), mags, phases):
            real, imag = self.rectangular(mag, phase)
            rows.append(f"{frequency} {real:.12g} {imag:.12g}")
        self.dataset("wave.dat", "frequency real_t imag_t\n" + "\n".join(rows) + "\n")
        common = {"file": "wave.dat", "real_vector": "real_t", "imag_vector": "imag_t"}
        pm = self.evaluate({"id": "pm", "kind": "phase_margin", **common, "unit": "deg",
                            "operator": "ge", "limit": 0})
        fc = self.evaluate({"id": "fc", "kind": "crossover", **common, "unit": "Hz",
                            "operator": "le", "limit": 10000})
        self.assertEqual("PASS", pm["status"])
        self.assertAlmostEqual(22.5, pm["metrics"][0]["value"], places=3)
        self.assertAlmostEqual(10 ** 2.5, fc["metrics"][0]["value"], places=3)

    def test_stable_and_unstable_loop_sign_fixtures(self):
        # Positive low-frequency T, log-magnitude interpolation gives phase -60 => PM 120.
        real, imag = self.rectangular(0.5, -120)
        self.dataset("wave.dat", f"frequency real_t imag_t\n1 2 0\n10 {real:.12g} {imag:.12g}\n")
        check = {"id": "pm", "kind": "phase_margin", "file": "wave.dat", "real_vector": "real_t",
                 "imag_vector": "imag_t", "unit": "deg", "operator": "ge", "limit": 0}
        stable = self.evaluate(check)
        self.assertEqual("PASS", stable["status"])
        self.assertAlmostEqual(120, stable["metrics"][0]["value"], places=6)
        # More than 180 degrees lag after a sampled phase progression gives negative margin.
        points = [(2, 0), (1.5, -170), (0.5, 160)]
        rows = []
        for frequency, (mag, phase) in zip((1, 5, 10), points):
            real, imag = self.rectangular(mag, phase)
            rows.append(f"{frequency} {real:.12g} {imag:.12g}")
        self.dataset("wave.dat", "frequency real_t imag_t\n" + "\n".join(rows) + "\n")
        unstable = self.evaluate(check)
        self.assertEqual("FAIL", unstable["status"])
        self.assertLess(unstable["metrics"][0]["value"], 0)

    def test_integrating_loop_with_negative_real_part_has_positive_margin(self):
        # T=K/(s*(1+s/p)); its low-frequency phase approaches -90 degrees,
        # while its real part is negative at every finite positive frequency.
        p = 10.0
        omega_cross = 5.0
        k = omega_cross * math.sqrt(1.0 + (omega_cross / p) ** 2)
        rows = []
        for omega in (1.0, omega_cross, 10.0):
            denominator = 1.0 + (omega / p) ** 2
            real = -k / p / denominator
            imag = -k / omega / denominator
            rows.append(f"{omega:g} {real:.15g} {imag:.15g}")
        self.dataset("wave.dat", "frequency real_t imag_t\n" + "\n".join(rows) + "\n")
        check = {"id": "pm", "kind": "phase_margin", "file": "wave.dat", "real_vector": "real_t",
                 "imag_vector": "imag_t", "unit": "deg", "operator": "ge", "limit": 60}
        result = self.evaluate(check)
        self.assertEqual("PASS", result["status"])
        self.assertAlmostEqual(63.4349488, result["metrics"][0]["value"], places=5)

    def test_failed_operating_point_prerequisite_invalidates_dependent_ac_metric(self):
        self.dataset("wave.dat", "time v(out)\n0 0.03\n1 0.03\n")
        operating_point = self.check("value", vector="v(out)", at=0, id="op", limit=0.01)
        dependent = self.check("value", vector="v(out)", at=1, id="ac", prerequisites=["op"])
        result = evaluate_case({"checks": [operating_point, dependent]}, self.root)
        self.assertEqual("INVALID", result["status"])
        self.assertEqual("FAIL", result["metrics"][0]["status"])
        self.assertEqual("INVALID", result["metrics"][1]["status"])
        self.assertIn("prerequisite 'op' is FAIL", result["reasons"][-1])

    def test_prerequisites_must_reference_an_earlier_passing_check(self):
        self.dataset("wave.dat", "time v(out)\n0 1\n1 1\n")
        first = self.check("value", vector="v(out)", at=0, id="first")
        after = self.check("value", vector="v(out)", at=1, id="after", prerequisites=["missing"])
        result = evaluate_case({"checks": [first, after]}, self.root)
        self.assertEqual("INVALID", result["status"])
        self.assertEqual("INVALID", result["metrics"][1]["status"])

    def test_missing_crossing_or_wrong_low_frequency_sign_is_invalid(self):
        self.dataset("wave.dat", "frequency real_t imag_t\n1 2 0\n10 1.5 0\n")
        check = {"id": "pm", "kind": "phase_margin", "file": "wave.dat", "real_vector": "real_t",
                 "imag_vector": "imag_t", "unit": "deg", "operator": "ge", "limit": 0}
        self.assertEqual("INVALID", self.evaluate(check)["status"])
        self.dataset("wave.dat", "frequency real_t imag_t\n1 -2 0\n10 -0.5 0\n")
        self.assertEqual("INVALID", self.evaluate(check)["status"])

    def test_rejects_positive_phase_direction_and_missing_high_to_low_coverage(self):
        rows = []
        for frequency, mag, phase in [(1, 2, 0), (10, 0.5, 45)]:
            real, imag = self.rectangular(mag, phase)
            rows.append(f"{frequency} {real:.12g} {imag:.12g}")
        self.dataset("wave.dat", "frequency real_t imag_t\n" + "\n".join(rows) + "\n")
        check = {"id": "pm", "kind": "phase_margin", "file": "wave.dat", "real_vector": "real_t",
                 "imag_vector": "imag_t", "unit": "deg", "operator": "ge", "limit": 0}
        self.assertEqual("INVALID", self.evaluate(check)["status"])
        self.dataset("wave.dat", "frequency real_t imag_t\n1 0.5 0\n10 2 0\n")
        self.assertEqual("INVALID", self.evaluate(check)["status"])
        self.dataset("wave.dat", "frequency real_t imag_t\n1 2 0\n5 0 0\n10 0.5 0\n")
        self.assertEqual("INVALID", self.evaluate(check)["status"])

    def test_rejects_duplicate_names_malformed_rows_nonfinite_and_missing_vectors(self):
        check = self.check("value", vector="v(out)", at=0)
        fixtures = [
            "time v(out) v(out)\n0 1 1\n",
            "time v(out)\n0 1\n1 broken\n",
            "time v(out)\n0 1\n1 nan\n",
            "time v(out)\n0 1 2\n",
            "time v(out)\n0 1\n\n1 2\n",
        ]
        for fixture in fixtures:
            self.dataset("wave.dat", fixture)
            with self.subTest(fixture=fixture):
                self.assertEqual("INVALID", self.evaluate(check)["status"])
        self.dataset("wave.dat", "time v(in)\n0 1\n")
        self.assertEqual("INVALID", self.evaluate(check)["status"])

    def test_rejects_nonincreasing_scale_and_insufficient_settling_coverage(self):
        self.dataset("wave.dat", "time v(out)\n0 0\n1 1\n1 2\n")
        self.assertEqual("INVALID", self.evaluate(self.check("value", vector="v(out)", at=0))["status"])
        self.dataset("wave.dat", "time v(out)\n0 0\n1 1\n")
        result = self.evaluate(self.check("settling", vector="v(out)", target=1, band=0.1,
                                          step_at=0, end=2))
        self.assertEqual("INVALID", result["status"])

    def test_settling_includes_interpolated_step_and_end_boundaries(self):
        self.dataset("wave.dat", "time v(out)\n0 0\n1 1\n2 1.1\n4 1\n")
        result = self.evaluate(self.check("settling", vector="v(out)", target=1, band=0.2,
                                          step_at=0.5, end=4, limit=2))
        self.assertEqual("PASS", result["status"])
        self.assertAlmostEqual(0.3, result["metrics"][0]["value"])
        self.dataset("wave.dat", "time v(out)\n0 0\n1 1\n2 2\n")
        result = self.evaluate(self.check("settling", vector="v(out)", target=1, band=0.2,
                                          step_at=0, end=1.5, limit=1))
        self.assertEqual("FAIL", result["status"])

    def test_rejects_settling_horizon_shorter_than_limit(self):
        self.dataset("wave.dat", "time v(out)\n0 1\n1 1\n2 1\n")
        result = self.evaluate(self.check("settling", vector="v(out)", target=1, band=0.1,
                                          step_at=0, end=2, limit=3))
        self.assertEqual("INVALID", result["status"])

    def test_rejects_nonmonotonic_alternate_scale_and_overflow_metric(self):
        self.dataset("wave.dat", "time sweep v(out)\n0 0 1\n1 2 2\n2 1 3\n")
        result = self.evaluate(self.check("value", scale="sweep", vector="v(out)", at=1))
        self.assertEqual("INVALID", result["status"])
        self.dataset("wave.dat", "time v(out)\n0 1.7e308\n1 -1.7e308\n")
        result = self.evaluate(self.check("delta", vector="v(out)", at=1, baseline_at=0))
        self.assertEqual("INVALID", result["status"])

    def test_interpolation_remains_correct_when_finite_scale_span_would_overflow(self):
        self.dataset("wave.dat", "time v(out)\n-1.7e308 0\n1.7e308 10\n")
        result = self.evaluate(self.check("value", vector="v(out)", at=0, limit=5))
        self.assertEqual("PASS", result["status"])
        self.assertEqual(5, result["metrics"][0]["value"])

    def test_requires_unique_nonempty_check_ids(self):
        self.dataset("wave.dat", "time v(out)\n0 1\n")
        check = self.check("value", vector="v(out)", at=0)
        check.pop("id")
        self.assertEqual("INVALID", evaluate_case({"checks": [check]}, self.root)["status"])
        check["id"] = "same"
        self.assertEqual("INVALID", evaluate_case({"checks": [check, dict(check)]}, self.root)["status"])

    def test_operating_point_single_row_is_supported_for_exact_scale_only(self):
        self.dataset("wave.dat", "op v(out)\n0 2.5\n")
        result = self.evaluate(self.check("value", vector="v(out)", at=0))
        self.assertEqual("PASS", result["status"])
        result = self.evaluate(self.check("value", vector="v(out)", at=1))
        self.assertEqual("INVALID", result["status"])


if __name__ == "__main__":
    unittest.main()
