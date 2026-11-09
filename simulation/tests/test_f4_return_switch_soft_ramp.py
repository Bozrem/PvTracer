"""Unit tests for Package F4: Dynamic Return-Switch Soft-Ramp Protocol (DYN-03).

SIM-07, Rule 3 & 5 Compliance:
- Verifies soft setpoint ramping protocol (ACQ-05) implemented in return_switch_study.py.
- Verifies soft-ramp waveform generation with 500 us ramp window and 500 us dwell.
- Verifies DYN-03 transient metric scoring:
  * Reverse-voltage floor >= -20.0 mV
  * Peak transient disturbance <= 20.0 mV
  * 1 ms settling residual <= 1.0 mV
- Deliberate failure detection:
  * Hard switching (protocol="baseline") on Tandem fails DYN-03 with > 500 mV peak deviation
    and > 500 mV 1 ms residual due to gate pinch-off cutoff spike.
  * Soft ramping (protocol="soft_ramp") on Tandem passes all DYN-03 requirements with margins > 19 mV.
- Live execution and verification of sensitivity study results across all 16 switch-parameter corners.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from simulation.pvtracer_sim.measurements import MeasurementError
from simulation.diagnostics.return_switch_study import (
    LIMIT_FLOOR_MIN_V,
    LIMIT_PEAK_DEV_V,
    LIMIT_RESIDUAL_1MS_V,
    build_sensitivity_matrix,
    evaluate_transition_data,
    make_transient_deck,
    resolve_ngspice,
    run_dual_mode_evaluation,
    run_single_condition,
    run_study,
)

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "simulation"
F4_RUNS_DIR = SIM / "runs/f4_return_switch_study"


class SoftRampWaveformGeneratorTests(unittest.TestCase):
    """Verify netlist and PWL waveform generation for soft-ramp protocol."""

    def test_soft_ramp_pwl_perovskite(self) -> None:
        """Perovskite soft-ramp generates PWL ramping from V_set_hold (1.369000V) to V_ramp (1.928560V)."""
        deck = make_transient_deck(
            profile="perovskite",
            protocol="soft_ramp",
            t_ramp_s=500e-6,
            t_dwell_s=500e-6,
            switch_delay_s=0.002,
            pulse_width_s=0.004,
            t_stop_s=0.010,
        )
        self.assertIn("PWL(0 1.369000 0.005000 1.369000 0.005500 1.928560 0.010000 1.928560)", deck)
        self.assertIn("X_RETURN_SW SOURCE 0 VCOMP SWEEP_EN 3V3 0 TS5A3159", deck)

    def test_soft_ramp_pwl_tandem(self) -> None:
        """Tandem soft-ramp generates PWL ramping from V_set_hold (1.470440V) to V_ramp (2.500000V)."""
        deck = make_transient_deck(
            profile="tandem",
            protocol="soft_ramp",
            t_ramp_s=500e-6,
            t_dwell_s=500e-6,
            switch_delay_s=0.002,
            pulse_width_s=0.004,
            t_stop_s=0.010,
        )
        self.assertIn("PWL(0 1.470440 0.005000 1.470440 0.005500 2.500000 0.010000 2.500000)", deck)
        self.assertIn("X_RETURN_SW SOURCE 0 VCOMP SWEEP_EN 3V3 0 TS5A3159", deck)

    def test_baseline_protocol_generates_dc_setpoint(self) -> None:
        """Baseline protocol generates constant DC setpoint line."""
        deck = make_transient_deck(profile="tandem", protocol="baseline")
        self.assertIn("V_SET VSET 0 DC 1.470440", deck)
        self.assertNotIn("PWL", deck)

    def test_unsupported_protocol_raises_value_error(self) -> None:
        """Specifying an unknown protocol must raise ValueError."""
        with self.assertRaises(ValueError):
            make_transient_deck(profile="tandem", protocol="unsupported_xyz")

    def test_custom_ramp_parameters(self) -> None:
        """Custom ramp times and ramp voltages are accurately reflected in PWL."""
        deck = make_transient_deck(
            profile="tandem",
            protocol="soft_ramp",
            t_ramp_s=200e-6,
            t_dwell_s=300e-6,
            v_ramp_set=2.450,
            switch_delay_s=0.002,
            pulse_width_s=0.004,
            t_stop_s=0.010,
        )
        # t_edge2 = 0.006. t_start = 0.006 - 0.0003 - 0.0002 = 0.0055. t_end = 0.0057.
        self.assertIn("0.005500 1.470440 0.005700 2.450000", deck)

    def test_deck_includes_inductive_harness(self) -> None:
        """Deck must include Kelvin harness inductance parameter (L_LEAD) and full photocurrent."""
        deck_tandem = make_transient_deck(profile="tandem", l_lead=2.0e-6)
        self.assertIn("L_LEAD=2e-06", deck_tandem)
        self.assertIn("IPH=0.017", deck_tandem)

        deck_perov = make_transient_deck(profile="perovskite", l_lead=50e-9)
        self.assertIn("L_LEAD=5e-08", deck_perov)
        self.assertIn("IPH=0.003", deck_perov)



class DYN03MetricScoringTests(unittest.TestCase):
    """Analytical verification of DYN-03 acceptance metric computation."""

    def test_perfect_waveform_passes(self) -> None:
        """Flat waveform at nominal terminal voltage passes all criteria."""
        with tempfile.TemporaryDirectory() as td:
            dat_path = Path(td) / "transient.dat"
            times = [round(k * 1e-5, 8) for k in range(1001)]
            lines = ["time v_cell v_sw v_comp"]
            for t in times:
                v_sw = 3.3 if 0.002 <= t <= 0.006 else 0.0
                lines.append(f"{t:.8e} 3.500000 {v_sw:.1f} 0.250000")
            dat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            res = evaluate_transition_data(dat_path)
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(res["status_reverse_voltage_floor"], "PASS")
            self.assertEqual(res["status_hold_to_sweep_peak_dev"], "PASS")
            self.assertEqual(res["status_hold_to_sweep_residual"], "PASS")
            self.assertEqual(res["status_sweep_to_hold_peak_dev"], "PASS")
            self.assertEqual(res["status_sweep_to_hold_residual"], "PASS")
            self.assertGreater(res["reverse_voltage_floor_margin_v"], 0.0)
            self.assertGreater(res["sweep_to_hold_peak_dev_margin_v"], 0.0)
            self.assertGreater(res["sweep_to_hold_residual_1ms_margin_v"], 0.0)

    def test_reverse_voltage_floor_breach_detected(self) -> None:
        """Floor dipping below -20.0 mV must trigger FAIL."""
        with tempfile.TemporaryDirectory() as td:
            dat_path = Path(td) / "transient.dat"
            times = [round(k * 1e-5, 8) for k in range(1001)]
            lines = ["time v_cell v_sw v_comp"]
            for t in times:
                v_cell = -0.025 if 0.00600 <= t <= 0.00605 else 3.500
                v_sw = 3.3 if 0.002 <= t <= 0.006 else 0.0
                lines.append(f"{t:.8e} {v_cell:.6f} {v_sw:.1f} 0.250000")
            dat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            res = evaluate_transition_data(dat_path)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(res["status_reverse_voltage_floor"], "FAIL")
            self.assertLess(res["reverse_voltage_floor_margin_v"], 0.0)

    def test_peak_deviation_breach_detected(self) -> None:
        """Peak transient deviation exceeding 20.0 mV must trigger FAIL."""
        with tempfile.TemporaryDirectory() as td:
            dat_path = Path(td) / "transient.dat"
            times = [round(k * 1e-5, 8) for k in range(1001)]
            lines = ["time v_cell v_sw v_comp"]
            for t in times:
                v_cell = 3.525 if 0.00600 <= t <= 0.00620 else 3.500
                v_sw = 3.3 if 0.002 <= t <= 0.006 else 0.0
                lines.append(f"{t:.8e} {v_cell:.6f} {v_sw:.1f} 0.250000")
            dat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            res = evaluate_transition_data(dat_path)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(res["status_sweep_to_hold_peak_dev"], "FAIL")
            self.assertLess(res["sweep_to_hold_peak_dev_margin_v"], 0.0)

    def test_residual_1ms_breach_detected(self) -> None:
        """1 ms residual deviation exceeding 1.0 mV must trigger FAIL."""
        with tempfile.TemporaryDirectory() as td:
            dat_path = Path(td) / "transient.dat"
            times = [round(k * 1e-5, 8) for k in range(1001)]
            lines = ["time v_cell v_sw v_comp"]
            for t in times:
                v_cell = 3.5015 if t >= 0.00600 else 3.500
                v_sw = 3.3 if 0.002 <= t <= 0.006 else 0.0
                lines.append(f"{t:.8e} {v_cell:.6f} {v_sw:.1f} 0.250000")
            dat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            res = evaluate_transition_data(dat_path)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(res["status_sweep_to_hold_residual"], "FAIL")
            self.assertLess(res["sweep_to_hold_residual_1ms_margin_v"], 0.0)


class DeliberateFailureDetectionTests(unittest.TestCase):
    """Deliberate failure detection under hard switching vs soft ramp (SIM-07)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.executable = resolve_ngspice()

    def test_baseline_hard_switching_fails_tandem_dyn03(self) -> None:
        """Hard return switching at active sink current with inductive harness causes severe cutoff spike (>500 mV) failing DYN-03."""
        with tempfile.TemporaryDirectory() as td:
            for l_lead in (50e-9, 2.0e-6):
                res = run_single_condition(
                    condition_id=f"tandem_baseline_hard_switch_{l_lead:g}",
                    profile="tandem",
                    output_dir=Path(td),
                    executable=self.executable,
                    protocol="baseline",
                    l_lead=l_lead,
                )
                # Must evaluate successfully to FAIL
                self.assertEqual(res["status"], "FAIL", f"Hard switching on Tandem (L={l_lead:g}) must FAIL DYN-03")
                self.assertEqual(res["status_sweep_to_hold_peak_dev"], "FAIL")
                self.assertEqual(res["status_sweep_to_hold_residual"], "FAIL")

                # Peak deviation must be massive (> 500 mV) due to gate pinch-off
                peak_dev_mv = abs(res["sweep_to_hold_peak_dev_v"]) * 1000.0
                residual_mv = abs(res["sweep_to_hold_residual_1ms_v"]) * 1000.0
                self.assertGreater(peak_dev_mv, 500.0, f"Expected > 500 mV cutoff spike, got {peak_dev_mv:.2f} mV")
                self.assertGreater(residual_mv, 500.0, f"Expected > 500 mV 1ms residual, got {residual_mv:.2f} mV")

    def test_soft_ramp_protocol_passes_tandem_dyn03(self) -> None:
        """Soft ramping sink current prior to return switch eliminates spike (< 0.1 mV) passing DYN-03 across nominal and worst-case inductance."""
        with tempfile.TemporaryDirectory() as td:
            for l_lead in (50e-9, 2.0e-6):
                res = run_single_condition(
                    condition_id=f"tandem_soft_ramp_{l_lead:g}",
                    profile="tandem",
                    output_dir=Path(td),
                    executable=self.executable,
                    protocol="soft_ramp",
                    l_lead=l_lead,
                )
                self.assertEqual(res["status"], "PASS", f"Soft ramping on Tandem (L={l_lead:g}) must PASS DYN-03: {res}")
                self.assertEqual(res["status_sweep_to_hold_peak_dev"], "PASS")
                self.assertEqual(res["status_sweep_to_hold_residual"], "PASS")
                self.assertEqual(res["status_reverse_voltage_floor"], "PASS")

                # Verify disturbance is negligible (< 1.0 mV, actual ~0.05 mV)
                peak_dev_mv = abs(res["sweep_to_hold_peak_dev_v"]) * 1000.0
                residual_mv = abs(res["sweep_to_hold_residual_1ms_v"]) * 1000.0
                self.assertLess(peak_dev_mv, 1.0, f"Expected < 1.0 mV peak deviation under soft ramp, got {peak_dev_mv:.3f} mV")
                self.assertLess(residual_mv, 0.1, f"Expected < 0.1 mV residual under soft ramp, got {residual_mv:.3f} mV")
                self.assertGreater(res["reverse_voltage_floor_v"], 5.0, "Floor must be > +5.0 V")

    def test_dual_mode_evaluation_api(self) -> None:
        """Verify run_dual_mode_evaluation helper asserts deliberate failure on baseline and compliance on soft ramp."""
        with tempfile.TemporaryDirectory() as td:
            res = run_dual_mode_evaluation(output_dir=Path(td), executable=self.executable, profile="tandem", l_lead=2.0e-6)
            self.assertEqual(res["dual_mode_verdict"], "PASS")
            self.assertTrue(res["baseline_fail_detected"])
            self.assertTrue(res["soft_ramp_compliant"])


class F4ReturnSwitchSensitivityMatrixTests(unittest.TestCase):
    """Verify full 16-corner sensitivity matrix compliance under soft-ramp protocol with inductive harness."""

    def test_sensitivity_matrix_defines_16_conditions(self) -> None:
        """Matrix must specify exactly 16 conditions with inductive harness parasitics."""
        matrix = build_sensitivity_matrix()
        self.assertEqual(len(matrix), 16)
        perov_conds = [c for c in matrix if c["profile"] == "perovskite"]
        tandem_conds = [c for c in matrix if c["profile"] == "tandem"]
        self.assertEqual(len(perov_conds), 8)
        self.assertEqual(len(tandem_conds), 8)

        # Verify all conditions carry l_lead
        for cond in matrix:
            self.assertIn("l_lead", cond)

        # Verify worst-case harness conditions carry 2.0 uH per ENV-04
        p_max = next(c for c in matrix if c["condition_id"] == "perovskite_harness_1r2")
        t_max = next(c for c in matrix if c["condition_id"] == "tandem_harness_1r2")
        self.assertEqual(p_max["l_lead"], 2.0e-6)
        self.assertEqual(t_max["l_lead"], 2.0e-6)

    def test_f4_run_artifacts_exist_and_all_pass(self) -> None:
        """Verify generated summary.json in simulation/runs/f4_return_switch_study has 16/16 PASS."""
        summary_path = F4_RUNS_DIR / "summary.json"
        report_path = F4_RUNS_DIR / "report.md"
        self.assertTrue(summary_path.is_file(), f"Missing artifact: {summary_path}")
        self.assertTrue(report_path.is_file(), f"Missing artifact: {report_path}")

        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        self.assertEqual(summary.get("protocol"), "soft_ramp")
        self.assertEqual(summary.get("conditions_count"), 16)
        self.assertEqual(summary.get("pass_count"), 16)
        self.assertEqual(summary.get("fail_count"), 0)
        self.assertEqual(summary.get("invalid_count"), 0)

        # Check each condition's margins and recorded parameters
        for cond in summary["conditions"]:
            cid = cond["condition_id"]
            self.assertEqual(cond["status"], "PASS", f"Condition {cid} is not PASS")
            self.assertGreater(cond["reverse_voltage_floor_margin_v"], 0.0, f"{cid} floor margin <= 0")
            self.assertGreater(cond["hold_to_sweep_peak_dev_margin_v"], 0.0, f"{cid} H->S peak margin <= 0")
            self.assertGreater(cond["hold_to_sweep_residual_1ms_margin_v"], 0.0, f"{cid} H->S res margin <= 0")
            self.assertGreater(cond["sweep_to_hold_peak_dev_margin_v"], 0.0, f"{cid} S->H peak margin <= 0")
            self.assertGreater(cond["sweep_to_hold_residual_1ms_margin_v"], 0.0, f"{cid} S->H res margin <= 0")
            self.assertIn("l_lead", cond.get("parameters", {}), f"{cid} missing l_lead in parameters")


if __name__ == "__main__":
    unittest.main()
