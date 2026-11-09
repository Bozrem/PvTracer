"""Unit tests for MOSFET suitability survey, thermal SOA, and comparative diagnostics.

Traceability:
- Track B Package B4 from docs/iteration-plan-2026-10-25.md
- Specification: ARCH-04, PWR-02, PWR-03, ENV-03, DYN-01, DYN-02
- Central Limits: simulation/pvtracer_sim/screening/limits.py
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import unittest

from simulation.diagnostics.mosfet_suitability import (
    analytical_transconductance,
    calculate_thermal_and_soa,
    evaluate_spec_power_bounds,
    get_survey_catalog,
)
from simulation.pvtracer_sim.screening.limits import get_requirement_limit

ROOT = Path(__file__).resolve().parents[2]
SIM_ROOT = ROOT / "simulation"
MODELS_DIR = SIM_ROOT / "models"
MANIFEST_PATH = MODELS_DIR / "manifest.json"
N7002_LIB = MODELS_DIR / "2n7002.lib"
CANDIDATES_DIR = SIM_ROOT / "circuits/candidates"


class MosfetModelManifestTests(unittest.TestCase):
    """Verify registration, schema, and SHA256 integrity of the 2N7002 vendor model."""

    def test_2n7002_file_exists_and_matches_sha256(self) -> None:
        """2n7002.lib must exist, be non-empty, and match manifest.json hash."""
        self.assertTrue(N7002_LIB.is_file(), f"Missing model file: {N7002_LIB}")
        content = N7002_LIB.read_bytes()
        self.assertGreater(len(content), 0, "Model file 2n7002.lib must not be empty")

        calculated_sha = hashlib.sha256(content).hexdigest()

        self.assertTrue(MANIFEST_PATH.is_file(), f"Missing manifest file: {MANIFEST_PATH}")
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        entries = [m for m in manifest.get("models", []) if m.get("name") == "2N7002"]
        self.assertEqual(len(entries), 1, "2N7002 must have exactly one entry in manifest.json")

        entry = entries[0]
        self.assertEqual(entry["local_file"], "2n7002.lib")
        self.assertEqual(entry["sha256"], calculated_sha, "Manifest SHA256 does not match 2n7002.lib")
        self.assertEqual(entry["subcircuit"], "2N7002")
        self.assertEqual(entry["pin_order"], "D G S")
        self.assertIn("limitations", entry)
        self.assertGreater(len(entry["limitations"]), 0)

    def test_candidate_circuit_files_exist_and_instantiate_2n7002(self) -> None:
        """Candidate circuit files must exist and reference 2N7002 subcircuit."""
        cand_undeg = CANDIDATES_DIR / "channel_2n7002.cir"
        cand_rs = CANDIDATES_DIR / "channel_rsource_2n7002.cir"

        self.assertTrue(cand_undeg.is_file(), f"Missing candidate: {cand_undeg}")
        self.assertTrue(cand_rs.is_file(), f"Missing candidate: {cand_rs}")

        text_undeg = cand_undeg.read_text(encoding="utf-8")
        text_rs = cand_rs.read_text(encoding="utf-8")

        self.assertIn(".subckt PVTRACER_CHANNEL", text_undeg)
        self.assertIn(".subckt PVTRACER_CHANNEL", text_rs)
        self.assertIn("2N7002", text_undeg)
        self.assertIn("2N7002", text_rs)
        self.assertIn("R_SOURCE", text_rs)
        self.assertIn("C_PLUS", text_rs)


class MosfetThermalAndSoaAnalyticalTests(unittest.TestCase):
    """Analytical fixtures and limit verification for thermal dissipation and SOA."""

    def test_central_limits_consistency(self) -> None:
        """PWR-02 and ENV-03 limits must match authoritative central table."""
        pwr02 = get_requirement_limit("PWR-02")["parameters"]
        env03 = get_requirement_limit("ENV-03")["parameters"]

        self.assertEqual(pwr02["tandem_rectangular_power_bound_w"], 0.0884)
        self.assertEqual(pwr02["electronics_full_scale_fixture_bound_w"], 0.120)
        self.assertEqual(env03["precision_max_c"], 65.0)

    def test_thermal_calculation_fixture_tandem_typical(self) -> None:
        """Verify analytical hand calculation for 88.4 mW at 65 °C with Rth_ja = 350 °C/W."""
        # P = 88.4 mW, Rth_ja = 350 °C/W => Delta T = 0.0884 * 350 = 30.94 °C
        # Tj = 65.0 + 30.94 = 95.94 °C
        # Tj_margin = 150.0 - 95.94 = 54.06 °C
        # Derated Pd at 65 °C: 0.350 - (65 - 25) * (0.350 / 125) = 0.350 - 40 * 0.0028 = 0.238 W
        res = calculate_thermal_and_soa(
            power_w=0.0884,
            tamb_c=65.0,
            rth_ja_c_per_w=350.0,
            tj_max_c=150.0,
            pd_rating_25c_w=0.350,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertAlmostEqual(res["delta_t_c"], 30.94, places=2)
        self.assertAlmostEqual(res["tj_c"], 95.94, places=2)
        self.assertAlmostEqual(res["tj_margin_c"], 54.06, places=2)
        self.assertAlmostEqual(res["pd_derated_w"], 0.238, places=3)
        self.assertAlmostEqual(res["power_margin_w"], 0.238 - 0.0884, places=4)

    def test_thermal_calculation_fixture_tandem_worst_case(self) -> None:
        """Verify analytical hand calculation for 88.4 mW at 65 °C with Rth_ja = 417 °C/W."""
        # Delta T = 0.0884 * 417 = 36.8628 °C
        # Tj = 65.0 + 36.8628 = 101.8628 °C
        # Tj_margin = 150.0 - 101.8628 = 48.1372 °C
        res = calculate_thermal_and_soa(
            power_w=0.0884,
            tamb_c=65.0,
            rth_ja_c_per_w=417.0,
            tj_max_c=150.0,
            pd_rating_25c_w=0.350,
        )
        self.assertEqual(res["status"], "PASS")
        self.assertAlmostEqual(res["delta_t_c"], 36.8628, places=3)
        self.assertAlmostEqual(res["tj_c"], 101.8628, places=3)
        self.assertAlmostEqual(res["tj_margin_c"], 48.1372, places=3)
        self.assertGreater(res["tj_margin_c"], 40.0)

    def test_thermal_calculation_fixture_fixture_bound_120mw(self) -> None:
        """Verify analytical calculation for fixture bound 120 mW at 65 °C (PWR-03)."""
        # Typical: Delta T = 0.120 * 350 = 42.0 °C => Tj = 107.0 °C, margin = 43.0 °C
        res_typ = calculate_thermal_and_soa(
            power_w=0.120,
            tamb_c=65.0,
            rth_ja_c_per_w=350.0,
            tj_max_c=150.0,
            pd_rating_25c_w=0.350,
        )
        self.assertEqual(res_typ["status"], "PASS")
        self.assertAlmostEqual(res_typ["tj_c"], 107.0, places=2)
        self.assertAlmostEqual(res_typ["tj_margin_c"], 43.0, places=2)

        # Worst-case pad: Delta T = 0.120 * 417 = 50.04 °C => Tj = 115.04 °C, margin = 34.96 °C
        res_worst = calculate_thermal_and_soa(
            power_w=0.120,
            tamb_c=65.0,
            rth_ja_c_per_w=417.0,
            tj_max_c=150.0,
            pd_rating_25c_w=0.350,
        )
        self.assertEqual(res_worst["status"], "PASS")
        self.assertAlmostEqual(res_worst["tj_c"], 115.04, places=2)
        self.assertAlmostEqual(res_worst["tj_margin_c"], 34.96, places=2)

    def test_evaluate_spec_power_bounds_all_pass(self) -> None:
        """evaluate_spec_power_bounds must pass all 4 standard cases."""
        res = evaluate_spec_power_bounds()
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(len(res["cases"]), 4)
        for name, c in res["cases"].items():
            self.assertEqual(c["status"], "PASS", f"Subcase {name} failed")
            self.assertGreater(c["tj_margin_c"], 30.0)


class MosfetSuitabilitySim07FailureAndMalformedTests(unittest.TestCase):
    """Test malformed inputs and deliberately failing cases (SIM-07)."""

    def test_exceeding_power_rating_fails_sim07(self) -> None:
        """Power exceeding derated limit must FAIL per SIM-07."""
        # At 65 °C, derated Pd = 238 mW. A power of 300 mW exceeds derated limit.
        res = calculate_thermal_and_soa(
            power_w=0.300,
            tamb_c=65.0,
            rth_ja_c_per_w=350.0,
            tj_max_c=150.0,
            pd_rating_25c_w=0.350,
        )
        self.assertEqual(res["status"], "FAIL")
        self.assertLess(res["power_margin_w"], 0.0)

    def test_ambient_temperature_exceeding_tj_max_fails(self) -> None:
        """Tamb >= Tj_max must FAIL with explicit diagnostic."""
        res = calculate_thermal_and_soa(
            power_w=0.010,
            tamb_c=155.0,
            tj_max_c=150.0,
        )
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("exceeds or equals Tj_max", res["reason"])

    def test_negative_power_returns_invalid(self) -> None:
        """Negative power dissipation must return INVALID."""
        res = calculate_thermal_and_soa(power_w=-0.050)
        self.assertEqual(res["status"], "INVALID")
        self.assertIn("Power must be nonnegative", res["reason"])

    def test_negative_thermal_resistance_returns_invalid(self) -> None:
        """Non-positive thermal resistance must return INVALID."""
        res = calculate_thermal_and_soa(power_w=0.050, rth_ja_c_per_w=0.0)
        self.assertEqual(res["status"], "INVALID")
        res_neg = calculate_thermal_and_soa(power_w=0.050, rth_ja_c_per_w=-100.0)
        self.assertEqual(res_neg["status"], "INVALID")

    def test_non_finite_inputs_return_invalid(self) -> None:
        """NaN and infinite arguments must return INVALID."""
        for bad_val in (float("nan"), float("inf"), -float("inf")):
            res = calculate_thermal_and_soa(power_w=bad_val)
            self.assertEqual(res["status"], "INVALID")
            res_t = calculate_thermal_and_soa(power_w=0.050, tamb_c=bad_val)
            self.assertEqual(res_t["status"], "INVALID")


class MosfetSurveyCatalogAndTransconductanceTests(unittest.TestCase):
    """Test device survey catalog structure and analytical transconductance models."""

    def test_survey_catalog_contains_four_candidates(self) -> None:
        """Catalog must contain DMN2024, 2N7002, BSS138, and FDV301N."""
        catalog = get_survey_catalog()
        self.assertEqual(len(catalog), 4)
        families = {c["family"] for c in catalog}
        self.assertEqual(families, {"DMN2024", "2N7002", "BSS138", "FDV301N"})

        for c in catalog:
            self.assertGreater(c["vds_max_v"], 0.0)
            self.assertGreater(c["id_continuous_a"], 0.0)
            self.assertGreater(c["ciss_typ_pf"], 0.0)
            self.assertGreater(c["qg_typ_nc"], 0.0)
            self.assertGreater(c["rds_on_typ_ohm"], 0.0)

    def test_analytical_transconductance_weak_inversion_geometry_independent(self) -> None:
        """In weak inversion, gm = Id / (n * Vt) is independent of device size."""
        # At 25 °C, Vt = 25.69 mV. For Id = 3.0 mA, n = 1.5 => gm = 3e-3 / (1.5 * 0.02569) = 0.07784 S = 77.84 mS
        res = analytical_transconductance(id_a=0.003, vgs_v=1.0, vth_v=1.2, kp_a_per_v2=0.05, temp_c=25.0)
        self.assertAlmostEqual(res["vt_v"], 0.02569, places=4)
        self.assertAlmostEqual(res["gm_weak_s"], 0.07784, places=4)

    def test_analytical_transconductance_strong_inversion_size_dependence(self) -> None:
        """In strong inversion, gm = sqrt(2 * Kp * Id) scales with device size."""
        # Kp1 = 0.5 A/V^2 (small MOSFET) vs Kp2 = 50.0 A/V^2 (large power MOSFET)
        # Id = 3.0 mA: gm1 = sqrt(2 * 0.5 * 0.003) = sqrt(0.003) = 0.05477 S = 54.8 mS
        #              gm2 = sqrt(2 * 50.0 * 0.003) = sqrt(0.3) = 0.5477 S = 547.7 mS (10x higher)
        r_small = analytical_transconductance(id_a=0.003, vgs_v=2.0, vth_v=1.8, kp_a_per_v2=0.5)
        r_large = analytical_transconductance(id_a=0.003, vgs_v=0.9, vth_v=0.8, kp_a_per_v2=50.0)

        self.assertAlmostEqual(r_small["gm_strong_s"], 0.05477, places=4)
        self.assertAlmostEqual(r_large["gm_strong_s"], 0.5477, places=3)
        self.assertAlmostEqual(r_large["gm_strong_s"] / r_small["gm_strong_s"], 10.0, places=2)

    def test_effective_transconductance_with_source_degeneration(self) -> None:
        """Source degeneration gm_eff = gm / (1 + gm * Rs) swamps large device transconductance."""
        # For DMN2024: gm = 0.650 S, Rs = 30 ohm => gm_eff = 0.650 / (1 + 0.650 * 30) = 0.650 / 20.5 = 0.0317 S (1/31.5 ohm)
        # For 2N7002: gm = 0.030 S, Rs = 30 ohm => gm_eff = 0.030 / (1 + 0.030 * 30) = 0.030 / 1.9 = 0.0158 S (1/63.3 ohm)
        gm_dmn = 0.650
        gm_2n = 0.030
        rs = 30.0

        gm_eff_dmn = gm_dmn / (1.0 + gm_dmn * rs)
        gm_eff_2n = gm_2n / (1.0 + gm_2n * rs)

        # Raw gm ratio is 21.7x (0.650 / 0.030)
        self.assertAlmostEqual(gm_dmn / gm_2n, 21.67, places=1)
        # Degenerated gm ratio is compressed to only 2.0x (0.0317 / 0.0158)
        self.assertAlmostEqual(gm_eff_dmn / gm_eff_2n, 2.01, places=1)
        self.assertAlmostEqual(1.0 / gm_eff_dmn, 31.54, places=1)
        self.assertAlmostEqual(1.0 / gm_eff_2n, 63.33, places=1)


if __name__ == "__main__":
    unittest.main()
