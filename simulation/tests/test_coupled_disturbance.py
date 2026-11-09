"""Unit tests for coupled two-channel disturbance simulation and diagnostics (Track D, Package D1).

SIM-07 and Rule 3 & 5 Compliance:
- Verifies requirement limits for DYN-04, VER-03, and DYN-03.
- Analytical fixtures and synthetic waveform scoring for peak deviation and 1 ms residuals.
- Malformed inputs, missing columns, and empty data handling.
- Deliberate failure detection (asserts that exceeding 5 mV peak or 1 mV residual returns FAIL).
- Deck generation verification for Case A (Tandem aggressor) and Case B (Perovskite aggressor).
- Integration test executing diagnostic routine on candidate deck and verifying runner execution.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path
import shutil
import tempfile
import unittest

from simulation.pvtracer_sim.measurements import _read_wrdata, MeasurementError
from simulation.pvtracer_sim.runner import run_case
from simulation.diagnostics.coupled_disturbance import (
    LIMIT_VICTIM_V_PEAK_MV,
    LIMIT_VICTIM_V_RESIDUAL_MV,
    LIMIT_VCOMP_PEAK_MV,
    LIMIT_VCOMP_RESIDUAL_MV,
    CHANNEL_CANDIDATE,
    BOOSTER_CANDIDATE,
    analyze_coupled_trace,
    find_ngspice,
    generate_coupled_deck,
    run_coupled_diagnostic,
)

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
CASE_JSON = SIM / "cases/coupled_channels_disturbance.json"
CASE_DECK = SIM / "cases/decks/coupled_channels.cir"


def write_synthetic_wrdata(
    file_path: Path,
    times: list[float],
    v_victim: list[float],
    v_comp: list[float],
    i_aggressor: list[float],
    v_victim_meas: list[float],
    i_victim_rep: list[float],
) -> None:
    """Helper to write synthetic wrdata dat file formatted identically to ngspice output."""
    lines = ["time v_victim v_comp i_aggressor v_victim_meas i_victim_rep\n"]
    for t, vv, vc, ia, vm, ir in zip(times, v_victim, v_comp, i_aggressor, v_victim_meas, i_victim_rep):
        lines.append(f" {t:.8e} {vv:.8e} {vc:.8e} {ia:.8e} {vm:.8e} {ir:.8e}\n")
    file_path.write_text("".join(lines), encoding="utf-8")


class CoupledDisturbanceAnalyticalTests(unittest.TestCase):
    """Analytical fixtures and synthetic waveform scoring tests per SIM-07."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_requirement_limits_constants(self) -> None:
        """Verify authoritative requirement limits match DYN-04, VER-03, and DYN-03."""
        self.assertEqual(LIMIT_VICTIM_V_PEAK_MV, 5.0)       # DYN-04
        self.assertEqual(LIMIT_VICTIM_V_RESIDUAL_MV, 1.0)   # DYN-04, VER-03
        self.assertEqual(LIMIT_VCOMP_PEAK_MV, 20.0)         # DYN-03
        self.assertEqual(LIMIT_VCOMP_RESIDUAL_MV, 1.0)      # DYN-03

    def test_synthetic_passing_trace(self) -> None:
        """Synthetic waveform with <5 mV peak and <1 mV residual scores PASS."""
        # 0 to 35 ms in 20 us steps
        n_pts = 1751
        times = [i * 20e-6 for i in range(n_pts)]
        v_victim = []
        v_comp = []
        i_aggressor = []
        v_victim_meas = []
        i_victim_rep = []

        for t in times:
            # Baseline: v_victim = 1.054 V, v_comp = 0.250 V
            vv = 1.054
            vc = 0.250
            ia = 0.0
            ir = 0.00287

            # Step at t = 10 ms (duration to 25 ms)
            if 0.010 <= t < 0.025:
                ia = 0.017
                dt = t - 0.010
                # Peak droop 2 mV on vcomp, decaying with tau=0.5 ms
                vc -= 0.002 * math.exp(-dt / 0.0005)
                # Victim peak dip 3 mV, decaying with tau=0.2 ms to 0.1 mV residual at 1 ms
                vv -= (0.0029 * math.exp(-dt / 0.0002) + 0.0001)
            elif t >= 0.025:
                # Release at t = 25 ms
                ia = 0.0
                dt = t - 0.025
                # Peak overshoot 1.5 mV on vcomp, decaying with tau=0.2 ms
                vc += 0.0015 * math.exp(-dt / 0.0002)
                # Victim peak overshoot 2 mV, decaying with tau=0.2 ms to -0.1 mV residual at 1 ms
                vv += (0.0021 * math.exp(-dt / 0.0002) - 0.0001)

            v_victim.append(vv)
            v_comp.append(vc)
            i_aggressor.append(ia)
            v_victim_meas.append(vv * 0.7)
            i_victim_rep.append(ir)

        dat_file = self.tmp_path / "passing.dat"
        write_synthetic_wrdata(dat_file, times, v_victim, v_comp, i_aggressor, v_victim_meas, i_victim_rep)

        res = analyze_coupled_trace(dat_file, t_step_s=0.010, t_rel_s=0.025)
        self.assertEqual(res["verdict"], "PASS")
        self.assertEqual(res["step_response"]["status"], "PASS")
        self.assertEqual(res["release_response"]["status"], "PASS")

        # Step response checks: dual assertion peak <= 5.0 mV and residual <= 1.0 mV
        self.assertLessEqual(res["step_response"]["victim_v_peak_dev_mv"], LIMIT_VICTIM_V_PEAK_MV)
        self.assertAlmostEqual(res["step_response"]["victim_v_peak_dev_mv"], 3.0, delta=0.2)
        self.assertLessEqual(abs(res["step_response"]["victim_v_residual_mv"]), LIMIT_VICTIM_V_RESIDUAL_MV)
        self.assertAlmostEqual(res["step_response"]["victim_v_residual_mv"], -0.1, delta=0.05)
        self.assertGreaterEqual(res["step_response"]["v_peak_margin_mv"], 0.0)
        self.assertGreaterEqual(res["step_response"]["v_margin_mv"], 0.0)
        self.assertAlmostEqual(res["step_response"]["vcomp_peak_droop_mv"], -2.0, delta=0.2)

        # Release response checks: dual assertion peak <= 5.0 mV and residual <= 1.0 mV
        self.assertLessEqual(res["release_response"]["victim_v_peak_dev_mv"], LIMIT_VICTIM_V_PEAK_MV)
        self.assertAlmostEqual(res["release_response"]["victim_v_peak_dev_mv"], 2.0, delta=0.2)
        self.assertLessEqual(abs(res["release_response"]["victim_v_residual_mv"]), LIMIT_VICTIM_V_RESIDUAL_MV)
        self.assertAlmostEqual(res["release_response"]["victim_v_residual_mv"], 0.0, delta=0.05)
        self.assertGreaterEqual(res["release_response"]["v_peak_margin_mv"], 0.0)
        self.assertGreaterEqual(res["release_response"]["v_margin_mv"], 0.0)
        self.assertAlmostEqual(res["release_response"]["vcomp_peak_overshoot_mv"], 1.5, delta=0.2)

    def test_deliberate_failure_victim_peak_exceeded(self) -> None:
        """Synthetic waveform with peak deviation > 5.0 mV (e.g. 6.0 mV) and residual <= 1.0 mV (0.2 mV) must return FAIL per SIM-07."""
        n_pts = 1751
        times = [i * 20e-6 for i in range(n_pts)]
        v_victim = []
        v_comp = []
        i_aggressor = []
        v_victim_meas = []
        i_victim_rep = []

        for t in times:
            vv = 1.054
            vc = 0.250
            ia = 0.0
            ir = 0.00287

            if 0.010 <= t < 0.025:
                ia = 0.017
                dt = t - 0.010
                # 6.0 mV peak deviation with fast decay (tau = 0.2 ms) settling to 0.2 mV residual
                vv -= (0.0058 * math.exp(-dt / 0.0002) + 0.0002)
            elif t >= 0.025:
                ia = 0.0
                dt = t - 0.025
                vv += (0.0020 * math.exp(-dt / 0.0005) + 0.0001)

            v_victim.append(vv)
            v_comp.append(vc)
            i_aggressor.append(ia)
            v_victim_meas.append(vv * 0.7)
            i_victim_rep.append(ir)

        dat_file = self.tmp_path / "failing_peak.dat"
        write_synthetic_wrdata(dat_file, times, v_victim, v_comp, i_aggressor, v_victim_meas, i_victim_rep)

        res = analyze_coupled_trace(dat_file, t_step_s=0.010, t_rel_s=0.025)
        # Peak exceeds 5.0 mV limit (~6.0 mV)
        self.assertGreater(res["step_response"]["victim_v_peak_dev_mv"], LIMIT_VICTIM_V_PEAK_MV)
        self.assertLess(res["step_response"]["v_peak_margin_mv"], 0.0)
        # Residual is well within 1.0 mV limit (~0.2 mV)
        self.assertLessEqual(abs(res["step_response"]["victim_v_residual_mv"]), LIMIT_VICTIM_V_RESIDUAL_MV)
        # But dual-assertion MUST score FAIL per DYN-04 and SIM-07
        self.assertEqual(res["step_response"]["status"], "FAIL")
        self.assertEqual(res["verdict"], "FAIL")

    def test_deliberate_failure_victim_residual_exceeded(self) -> None:
        """Synthetic waveform with victim residual > 1.0 mV must return FAIL."""
        n_pts = 1751
        times = [i * 20e-6 for i in range(n_pts)]
        v_victim = []
        v_comp = []
        i_aggressor = []
        v_victim_meas = []
        i_victim_rep = []

        for t in times:
            vv = 4.471
            vc = 0.250
            ia = 0.003 if 0.010 <= t < 0.025 else 0.0
            ir = 0.016

            if 0.010 <= t < 0.025:
                # Failing residual: -1.5 mV steady residual at 1 ms (limit is 1.0 mV)
                vv -= 0.0015
            elif t >= 0.025:
                vv += 0.0015

            v_victim.append(vv)
            v_comp.append(vc)
            i_aggressor.append(ia)
            v_victim_meas.append(vv * 0.35)
            i_victim_rep.append(ir)

        dat_file = self.tmp_path / "failing_residual.dat"
        write_synthetic_wrdata(dat_file, times, v_victim, v_comp, i_aggressor, v_victim_meas, i_victim_rep)

        res = analyze_coupled_trace(dat_file, t_step_s=0.010, t_rel_s=0.025)
        self.assertEqual(res["verdict"], "FAIL")
        self.assertEqual(res["step_response"]["status"], "FAIL")
        self.assertEqual(res["release_response"]["status"], "FAIL")
        self.assertGreater(abs(res["step_response"]["victim_v_residual_mv"]), 1.0)
        self.assertLess(res["step_response"]["v_margin_mv"], 0.0)

    def test_deliberate_failure_vcomp_droop_exceeded(self) -> None:
        """Synthetic waveform with VCOMP droop > 20 mV must return FAIL."""
        n_pts = 1751
        times = [i * 20e-6 for i in range(n_pts)]
        v_victim = [1.054] * n_pts
        v_comp = []
        i_aggressor = [0.0] * n_pts
        v_victim_meas = [0.7] * n_pts
        i_victim_rep = [0.0028] * n_pts

        for t in times:
            vc = 0.250
            if 0.010 <= t < 0.025:
                dt = t - 0.010
                # 25 mV droop exceeds 20 mV limit
                vc -= 0.025 * math.exp(-dt / 0.0005)
            v_comp.append(vc)

        dat_file = self.tmp_path / "failing_droop.dat"
        write_synthetic_wrdata(dat_file, times, v_victim, v_comp, i_aggressor, v_victim_meas, i_victim_rep)

        res = analyze_coupled_trace(dat_file, t_step_s=0.010, t_rel_s=0.025)
        self.assertEqual(res["step_response"]["status"], "FAIL")
        self.assertGreater(abs(res["step_response"]["vcomp_peak_droop_mv"]), 20.0)
        self.assertLess(res["step_response"]["vcomp_margin_mv"], 0.0)


class CoupledDisturbanceMalformedInputsTests(unittest.TestCase):
    """Test handling of malformed files, missing columns, and empty series."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_empty_dat_file_raises_error(self) -> None:
        """Empty data file must raise MeasurementError."""
        dat_file = self.tmp_path / "empty.dat"
        dat_file.write_text("", encoding="utf-8")
        with self.assertRaises(MeasurementError):
            analyze_coupled_trace(dat_file)

    def test_missing_column_raises_key_error(self) -> None:
        """File missing required v_victim or v_comp column must raise KeyError."""
        dat_file = self.tmp_path / "missing_col.dat"
        lines = [
            "time v_comp i_aggressor v_victim_meas i_victim_rep\n",
            " 0.00000000e+00 2.50000000e-01 0.00000000e+00 7.00000000e-01 2.80000000e-03\n",
            " 1.00000000e-02 2.50000000e-01 0.00000000e+00 7.00000000e-01 2.80000000e-03\n",
        ]
        dat_file.write_text("".join(lines), encoding="utf-8")
        with self.assertRaises(KeyError):
            analyze_coupled_trace(dat_file)

    def test_truncated_time_series_raises_value_error(self) -> None:
        """File ending before step analysis window must raise ValueError."""
        dat_file = self.tmp_path / "truncated.dat"
        times = [0.0, 0.001, 0.002]  # Ends at 2 ms, step is at 10 ms
        v_victim = [1.054] * 3
        v_comp = [0.250] * 3
        i_aggressor = [0.0] * 3
        v_victim_meas = [0.7] * 3
        i_victim_rep = [0.0028] * 3
        write_synthetic_wrdata(dat_file, times, v_victim, v_comp, i_aggressor, v_victim_meas, i_victim_rep)
        with self.assertRaises(ValueError):
            analyze_coupled_trace(dat_file, t_step_s=0.010, t_rel_s=0.025)


class CoupledDisturbanceDeckGenerationTests(unittest.TestCase):
    """Deck generation and parameter binding tests."""

    def test_candidate_circuit_files_exist(self) -> None:
        """Verify leading candidate circuit files exist."""
        self.assertTrue(CHANNEL_CANDIDATE.is_file(), f"Missing: {CHANNEL_CANDIDATE}")
        self.assertTrue(BOOSTER_CANDIDATE.is_file(), f"Missing: {BOOSTER_CANDIDATE}")

    def test_generate_deck_case_a(self) -> None:
        """Verify Case A deck includes Tandem aggressor and Perovskite victim with differential Kelvin probe."""
        deck = generate_coupled_deck("case_a", rbleed=100.0)
        self.assertIn("Case A", deck)
        self.assertIn("RBLEED=100", deck)
        self.assertIn("SWEEP_EN_P 0 DC 0", deck)  # Victim holding
        self.assertIn("SWEEP_EN_T 0 DC 3.3", deck)  # Aggressor active
        self.assertIn("X_CHAN_P", deck)
        self.assertIn("X_CHAN_T", deck)
        self.assertIn("VCOMP_BOOSTER_DUAL_FB", deck)
        self.assertIn(".ic v(vcomp)=0.250", deck)
        self.assertIn("v_victim = v(CELL_P_P) - v(CELL_M_P)", deck)

    def test_generate_deck_case_b(self) -> None:
        """Verify Case B deck includes Perovskite aggressor and Tandem victim with differential Kelvin probe."""
        deck = generate_coupled_deck("case_b", rbleed=100.0)
        self.assertIn("Case B", deck)
        self.assertIn("RBLEED=100", deck)
        self.assertIn("SWEEP_EN_T 0 DC 0", deck)  # Victim holding
        self.assertIn("SWEEP_EN_P 0 DC 3.3", deck)  # Aggressor active
        self.assertIn("X_CHAN_T", deck)
        self.assertIn("X_CHAN_P", deck)
        self.assertIn(".ic v(vcomp)=0.250", deck)
        self.assertIn("v_victim = v(CELL_P_T) - v(CELL_M_T)", deck)

    def test_generate_deck_invalid_case_raises(self) -> None:
        """Unsupported case name must raise ValueError."""
        with self.assertRaises(ValueError):
            generate_coupled_deck("case_c")


@unittest.skipUnless(shutil.which("ngspice") or Path("/opt/homebrew/bin/ngspice").is_file(), "ngspice not found")
class CoupledDisturbanceSpiceExecutionTests(unittest.TestCase):
    """Live SPICE simulation tests for coupled disturbance."""

    def test_case_json_qualification_is_true(self) -> None:
        """Verify qualification field is true in coupled_channels_disturbance.json."""
        self.assertTrue(CASE_JSON.is_file(), f"Missing: {CASE_JSON}")
        meta = json.loads(CASE_JSON.read_text(encoding="utf-8"))
        self.assertTrue(meta.get("qualification"), "Case must be qualified (qualification: true)")

    def test_runner_executes_coupled_channels_disturbance(self) -> None:
        """Verify simulation runner executes qualified case and passes."""
        case = json.loads(CASE_JSON.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            report = run_case(case, simulation_root=SIM, output_root=td)
            self.assertEqual(report.get("status"), "PASS", f"coupled_channels_disturbance failed: {report.get('reasons')}")
            self.assertEqual(report.get("returncode"), 0)
            metrics = {m["id"]: m for m in report.get("metrics", [])}
            self.assertIn("step_residual_1ms", metrics)
            self.assertIn("release_residual_1ms", metrics)
            self.assertEqual(metrics["step_residual_1ms"]["status"], "PASS")
            self.assertEqual(metrics["release_residual_1ms"]["status"], "PASS")

    def test_diagnostic_case_a_enforces_peak_assertion(self) -> None:
        """Verify diagnostic script executes Case A and enforces dual assertion (detecting peak violation per DYN-04)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            res = run_coupled_diagnostic(case="case_a", rbleed=100.0, victim_hold_mode="mpp", output_dir=Path(tmpdir))
            # Diagnostic executes and evaluates both peak and residual metrics
            self.assertIn("verdict", res)
            self.assertIn("step_response", res)
            self.assertIn("release_response", res)
            step = res["step_response"]
            rel = res["release_response"]

            # Dual assertion metrics present
            self.assertIn("victim_v_peak_dev_mv", step)
            self.assertIn("victim_v_residual_mv", step)
            self.assertIn("victim_v_peak_dev_mv", rel)
            self.assertIn("victim_v_residual_mv", rel)

            # Uncompensated Perovskite loop excursion (> 5.0 mV) is accurately flagged FAIL per SIM-07
            self.assertGreater(step["victim_v_peak_dev_mv"], LIMIT_VICTIM_V_PEAK_MV)
            self.assertEqual(step["status"], "FAIL")
            self.assertEqual(res.get("verdict"), "FAIL")


if __name__ == "__main__":
    unittest.main()
