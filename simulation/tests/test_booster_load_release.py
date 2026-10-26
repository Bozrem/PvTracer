"""Unit tests for compliance booster load-release fix options (Package C2).

Tests:
1. Analytical fixtures and limit verification from limits table (SIM-07).
2. Model manifest verification for MMBT3906 vendor SPICE model.
3. Candidate circuit syntax and deck generation.
4. SPICE simulations verifying the failure mode of Option 1 (push-pull) and Option 3 (reduced cap),
   and the success of Option 2 (reduced bleed) and Option 4 (firmware pre-ramping).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from simulation.diagnostics.booster_load_release import (
    ACTIVE_SINK_CIR,
    BASELINE_CIR,
    BJT_NPN_LIB,
    BJT_PNP_LIB,
    DEFAULT_NGSPICE,
    LOAD_RELEASE_OPTIONS,
    PUSH_PULL_CIR,
    REDUCED_CAP_CIR,
    evaluate_candidate_option,
    make_load_release_ac_deck,
    make_load_release_tran_deck,
)
from simulation.diagnostics.booster_qualification import _score_segment
from simulation.pvtracer_sim.screening.limits import get_requirement_limit

ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = ROOT / "simulation/models"
MANIFEST_PATH = MODELS_DIR / "manifest.json"


class BoosterLoadReleaseAnalyticalTests(unittest.TestCase):
    """Analytical fixtures and synthetic waveform scoring tests."""

    def test_limits_table_consistency(self):
        """Verify DYN-01, DYN-03, PWR-01 limits are strictly loaded from central table."""
        d01 = get_requirement_limit("DYN-01")["parameters"]
        d03 = get_requirement_limit("DYN-03")["parameters"]
        pwr = get_requirement_limit("PWR-01")["parameters"]

        self.assertEqual(d01["nominal_phase_margin_min_deg"], 60.0)
        self.assertEqual(d01["corner_phase_margin_min_deg"], 45.0)
        self.assertEqual(d01["gain_margin_min_db"], 10.0)

        self.assertEqual(d03["return_transition_peak_deviation_v"], 0.020)
        self.assertEqual(d03["return_transition_settling_deviation_v"], 0.001)
        self.assertEqual(d03["return_transition_settling_time_s"], 0.001)

        self.assertEqual(pwr["continuous_hold_max_w"], 0.050)

    def test_score_segment_catches_failing_residual(self):
        """Synthetic waveform with slow discharge must fail DYN-03 1ms residual and settling."""
        # Baseline at 0.25 V, steps to 0.258 V at t=0.020, discharges with tau=50 ms
        times = [round(0.019 + k * 1e-5, 8) for k in range(1200)]  # 19 ms to 31 ms
        vcomp = []
        for t in times:
            if t <= 0.020:
                vcomp.append(0.250)
            else:
                dt = t - 0.020
                vcomp.append(0.250 + 0.008 * (2.71828 ** (-dt / 0.050)))

        scores = _score_segment(times, vcomp, 0.020, 0.030, band_v=0.001)
        self.assertEqual(scores["status"], "FAIL")
        self.assertFalse(scores["pass"])
        self.assertFalse(scores["dev_1ms_pass"])
        self.assertFalse(scores["settle_pass"])
        # At 1 ms, residual should be ~7.84 mV > 1.0 mV limit
        self.assertGreater(scores["dev_1ms_mv"], 1.0)
        self.assertGreater(scores["settle_time_ms"], 1.0)

    def test_score_segment_passes_fast_settling_response(self):
        """Synthetic waveform that settles within 0.4 ms must pass DYN-03."""
        times = [round(0.019 + k * 1e-5, 8) for k in range(1200)]
        vcomp = []
        for t in times:
            if t <= 0.020:
                vcomp.append(0.250)
            else:
                dt = t - 0.020
                # Fast critically damped decay: delta = 6 mV * exp(-dt / 0.0001)
                vcomp.append(0.250 + 0.006 * (2.71828 ** (-dt / 0.0001)))

        scores = _score_segment(times, vcomp, 0.020, 0.030, band_v=0.001)
        self.assertEqual(scores["status"], "PASS")
        self.assertTrue(scores["pass"])
        self.assertTrue(scores["dev_1ms_pass"])
        self.assertTrue(scores["settle_pass"])
        self.assertLess(abs(scores["dev_1ms_mv"]), 0.01)
        self.assertLess(scores["settle_time_ms"], 0.5)

    def test_score_segment_empty_input_returns_invalid(self):
        """Missing or out-of-range segment data must return INVALID per SIM-07."""
        scores = _score_segment([], [], 0.020, 0.030)
        self.assertEqual(scores["status"], "INVALID")
        self.assertFalse(scores["pass"])


class BoosterModelManifestTests(unittest.TestCase):
    """Verify registration and integrity of vendor models."""

    def test_mmbt3906_model_registration(self):
        """Verify MMBT3906 is registered in manifest.json with matching SHA256."""
        self.assertTrue(MANIFEST_PATH.is_file(), "manifest.json missing")
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        models = {m["name"]: m for m in manifest["models"]}

        self.assertIn("MMBT3906", models)
        pnp = models["MMBT3906"]
        self.assertEqual(pnp["local_file"], "mmbt3906.lib")
        self.assertEqual(pnp["pin_order"], "C B E")

        model_file = MODELS_DIR / pnp["local_file"]
        self.assertTrue(model_file.is_file(), f"{model_file} does not exist")
        actual_hash = hashlib.sha256(model_file.read_bytes()).hexdigest()
        self.assertEqual(actual_hash, pnp["sha256"], "MMBT3906 SHA256 mismatch")

    def test_candidate_circuit_files_exist(self):
        """Verify all Package C2 candidate files exist under simulation/circuits/candidates/."""
        self.assertTrue(BASELINE_CIR.is_file())
        self.assertTrue(PUSH_PULL_CIR.is_file())
        self.assertTrue(ACTIVE_SINK_CIR.is_file())
        self.assertTrue(REDUCED_CAP_CIR.is_file())


@unittest.skipUnless(shutil.which("ngspice") or Path(DEFAULT_NGSPICE).is_file(), "ngspice not installed")
class BoosterLoadReleaseSpiceTests(unittest.TestCase):
    """SPICE validation tests for all 4 candidate options."""

    def test_baseline_fails_load_release_at_25ma(self):
        """Baseline reproduces the review finding: +2.36 mV residual at 1 ms failing DYN-03."""
        with tempfile.TemporaryDirectory() as tmpdir:
            res = evaluate_candidate_option("baseline", skip_corners=True, output_dir=Path(tmpdir))
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(res["stability_pass"])
            self.assertFalse(res["transient_pass"])

            m = res["metrics"]
            self.assertFalse(m["release_pass"])
            self.assertAlmostEqual(m["release_dev_1ms_mv"], 2.36, delta=0.2)
            self.assertGreater(m["release_dev_1ms_mv"], 1.0)
            self.assertGreater(m["release_settle_time_ms"], 1.0)

    def test_option_1_push_pull_fails_due_to_single_supply_veb_physics(self):
        """Option 1 (Push-pull MMBT3906) cannot sink current at 0.25V and fails DYN-03 release."""
        with tempfile.TemporaryDirectory() as tmpdir:
            res = evaluate_candidate_option("option_1_push_pull", skip_corners=True, output_dir=Path(tmpdir))
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(res["stability_pass"])
            self.assertFalse(res["transient_pass"])

            m = res["metrics"]
            # Residual remains at ~2.36 mV because V_EB across PNP <= 0.25V < 0.65V (cut-off)
            self.assertFalse(m["release_pass"])
            self.assertAlmostEqual(m["release_dev_1ms_mv"], 2.36, delta=0.2)
            self.assertGreater(m["release_dev_1ms_mv"], 1.0)

    def test_option_2a_reduced_bleed_passes_all_specs_and_corners(self):
        """Option 2a (100 Ohm bleed) fully passes DYN-01, DYN-03, PWR-01, and 21 corners."""
        with tempfile.TemporaryDirectory() as tmpdir:
            res = evaluate_candidate_option("option_2a_bleed_100r", skip_corners=False, output_dir=Path(tmpdir))
            self.assertEqual(res["status"], "PASS")
            self.assertTrue(res["stability_pass"])
            self.assertTrue(res["transient_pass"])
            self.assertTrue(res["corners_pass"])

            m = res["metrics"]
            # DYN-03 Step
            self.assertTrue(m["step_pass"])
            self.assertLessEqual(abs(m["step_peak_dev_mv"]), 20.0)
            self.assertLessEqual(abs(m["step_dev_1ms_mv"]), 1.0)
            self.assertLessEqual(m["step_settle_time_ms"], 1.0)

            # DYN-03 Release
            self.assertTrue(m["release_pass"])
            self.assertLessEqual(abs(m["release_peak_dev_mv"]), 20.0)
            self.assertLessEqual(abs(m["release_dev_1ms_mv"]), 0.1)  # Outstanding ~0.076 mV residual
            self.assertLessEqual(m["release_settle_time_ms"], 0.5)

            # DYN-01 Stability: Phase margin >= 60 deg nominal, >= 45 deg corners
            self.assertGreaterEqual(m["minimum_phase_margin_deg"], 80.0)
            self.assertGreaterEqual(m["corners_min_pm_deg"], 80.0)
            self.assertGreaterEqual(m["minimum_gain_margin_db"], 10.0)

            # PWR-01 Power < 50 mW
            self.assertLess(m["quiescent_power_mw"], 10.0)

    def test_option_3a_reduced_cap_fails_dyn01_stability(self):
        """Option 3a (C3 = 10 uF) fails DYN-01 complete-loop stability (PM collapses to 44.2 deg)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            res = evaluate_candidate_option("option_3a_reduced_cap_10u", skip_corners=True, output_dir=Path(tmpdir))
            self.assertEqual(res["status"], "FAIL")
            self.assertFalse(res["stability_pass"])
            # Phase margin is 44.2 deg, strictly failing the 60.0 deg nominal limit
            self.assertLess(res["metrics"]["minimum_phase_margin_deg"], 60.0)

    def test_option_4b_firmware_preramping_passes_dyn03(self):
        """Option 4b (500 us firmware pre-ramping) achieves DYN-03 pass on baseline hardware."""
        with tempfile.TemporaryDirectory() as tmpdir:
            res = evaluate_candidate_option("option_4b_fw_ramp_500u", skip_corners=True, output_dir=Path(tmpdir))
            self.assertEqual(res["status"], "PASS")
            self.assertTrue(res["stability_pass"])
            self.assertTrue(res["transient_pass"])

            m = res["metrics"]
            self.assertLessEqual(m["release_peak_dev_mv"], 20.0)
            # From ramp end, residual is well under 0.1 mV and settles within 0.5 ms
            self.assertLessEqual(abs(m["dev_1ms_after_ramp_mv"]), 0.1)
            self.assertLessEqual(m["settle_time_after_ramp_ms"], 0.6)


if __name__ == "__main__":
    unittest.main()
