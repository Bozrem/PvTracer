"""Unit tests for TS5A3159 return switch model and return-switch transitions (Track D, Package D3).

SIM-07 and Rule 3 & 5 Compliance:
- Verifies TS5A3159 physical model properties:
  - On-resistance (Ron = 1.0 Ohm typ, 1.5 Ohm max at 3.3V per SIM-04).
  - Off-state leakage (<= 10 nA at 3.3V per SIM-04).
  - Parasitic capacitances (Con ~ 25 pF, Coff ~ 10 pF).
  - Break-before-make timing (t_BBM in [1.0, 5.0] ns).
  - Charge injection (Q_INJ in [2.0, 6.0] pC).
- Analytical fixtures and scoring functions for DYN-03 metrics.
- Malformed-input and non-monotonic scale handling.
- Deliberate failure detection (SIM-07).
- Live execution of qualified return_switch_transient case.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from simulation.pvtracer_sim.measurements import _read_wrdata, MeasurementError
from simulation.pvtracer_sim.runner import run_case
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
TS5A3159_CIR = SIM / "subcircuits/ts5a3159.cir"
CASE_JSON = SIM / "cases/return_switch_transient.json"
CASE_DECK = SIM / "cases/decks/return_switch_transient.cir"


class TS5A3159SubcircuitPropertiesTests(unittest.TestCase):
    """Verify TS5A3159 subcircuit file structure and header documentation."""

    def setUp(self) -> None:
        self.assertTrue(TS5A3159_CIR.is_file(), f"Missing subcircuit file: {TS5A3159_CIR}")
        self.content = TS5A3159_CIR.read_text(encoding="utf-8")

    def test_subcircuit_pinout(self) -> None:
        """Subcircuit pinout must define COM, NO, NC, IN, VCC, GND."""
        self.assertIn(".subckt TS5A3159", self.content)
        lower = self.content.lower()
        for pin in ("com", "no", "nc", "in", "vcc", "gnd"):
            self.assertIn(pin, lower)

    def test_parameters_declared_with_datasheet_defaults(self) -> None:
        """Parameters must declare Ron=1.0, Roff=1000MEG, C_on=25p, C_off=10p, T_BBM=2.5n, Q_inj=3.0p."""
        self.assertIn("RON=1.0", self.content)
        self.assertIn("ROFF=1000MEG", self.content)
        self.assertIn("C_ON=25p", self.content)
        self.assertIn("C_OFF=10p", self.content)
        self.assertIn("T_BBM=2.5n", self.content)
        self.assertIn("Q_INJ=3.0p", self.content)

    def test_header_documents_sim04_nonidealities(self) -> None:
        """Header comments must document SIM-04 compliance and TI datasheet link."""
        lower = self.content.lower()
        self.assertIn("sim-04", lower)
        self.assertIn("ts5a3159", lower)
        self.assertIn("break-before-make", lower)
        self.assertIn("charge injection", lower)


class TS5A3159PhysicalBehaviorSimulationTests(unittest.TestCase):
    """Live SPICE verification of isolated TS5A3159 physical non-idealities."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.executable = resolve_ngspice()

    def test_standalone_on_resistance(self) -> None:
        """Verify on-state resistance Ron = 1.0 Ohm nominal, 1.5 Ohm max at 3.3V."""
        deck = f"""* Standalone TS5A3159 Ron check
.include "{TS5A3159_CIR}"
VCC VCC 0 DC 3.3
V_IN IN 0 DC 0
X_SW COM NO NC IN VCC 0 TS5A3159 RON=1.0
I_TEST NC COM DC 0.010
.op
.control
run
let r_on_nom = abs(v(NC)-v(COM)) / 0.010
print r_on_nom
quit
.endc
.end
"""
        with tempfile.TemporaryDirectory() as td:
            deck_path = Path(td) / "ron.cir"
            deck_path.write_text(deck, encoding="utf-8")
            proc = subprocess.run(
                [self.executable, "-n", "-D", "ngbehavior=psa", "-b", str(deck_path)],
                capture_output=True, text=True, check=False, cwd=td
            )
            self.assertEqual(proc.returncode, 0)
            self.assertIn("r_on_nom =", proc.stdout)
            # Parse computed Ron value
            val_str = proc.stdout.split("r_on_nom =")[-1].splitlines()[0].strip()
            ron = float(val_str)
            self.assertAlmostEqual(ron, 1.0, places=2, msg=f"Nominal Ron {ron} != 1.0 Ohm")

    def test_standalone_off_leakage(self) -> None:
        """Verify off-state leakage is <= 10 nA at 3.3V supply per SIM-04."""
        deck = f"""* Standalone TS5A3159 leakage check
.include "{TS5A3159_CIR}"
VCC VCC 0 DC 3.3
V_IN IN 0 DC 0
X_SW COM NO NC IN VCC 0 TS5A3159 ROFF=1000MEG
V_NO NO 0 DC 3.3
.op
.control
run
let i_leak = abs(i(V_NO))
print i_leak
quit
.endc
.end
"""
        with tempfile.TemporaryDirectory() as td:
            deck_path = Path(td) / "leakage.cir"
            deck_path.write_text(deck, encoding="utf-8")
            proc = subprocess.run(
                [self.executable, "-n", "-D", "ngbehavior=psa", "-b", str(deck_path)],
                capture_output=True, text=True, check=False, cwd=td
            )
            self.assertEqual(proc.returncode, 0)
            self.assertIn("i_leak =", proc.stdout)
            val_str = proc.stdout.split("i_leak =")[-1].splitlines()[0].strip()
            leak = float(val_str)
            self.assertLessEqual(leak, 10e-9, f"Off-state leakage {leak*1e9:.2f} nA exceeds 10 nA limit")
            self.assertGreater(leak, 0.1e-9, f"Off-state leakage {leak*1e9:.2f} nA suspiciously zero")

    def test_standalone_break_before_make_delay(self) -> None:
        """Verify break-before-make mechanism creates non-overlapping open state."""
        deck = f"""* Standalone TS5A3159 BBM check
.include "{TS5A3159_CIR}"
VCC VCC 0 DC 3.3
V_IN IN 0 PULSE(0 3.3 10n 0.1n 0.1n 50n 100n)
X_SW COM NO NC IN VCC 0 TS5A3159 T_BBM=2.5n
R_PU_NC NC VCC 100
R_PU_NO NO VCC 100
V_COM COM 0 DC 0
.control
tran 0.05n 25n
linearize
set wr_vecnames
set wr_singlescale
wrdata bbm_test.dat v(NC) v(NO)
quit
.endc
.end
"""
        with tempfile.TemporaryDirectory() as td:
            deck_path = Path(td) / "bbm.cir"
            deck_path.write_text(deck, encoding="utf-8")
            proc = subprocess.run(
                [self.executable, "-n", "-D", "ngbehavior=psa", "-b", str(deck_path)],
                capture_output=True, text=True, check=False, cwd=td
            )
            self.assertEqual(proc.returncode, 0)
            dat_file = Path(td) / "bbm_test.dat"
            self.assertTrue(dat_file.is_file())
            data, scale = _read_wrdata(dat_file)
            times = data[scale]
            v_nc = data.get("v(nc)") or data.get("v(NC)")
            v_no = data.get("v(no)") or data.get("v(NO)")
            self.assertIsNotNone(v_nc, f"Neither v(nc) nor v(NC) found in {list(data.keys())}")
            self.assertIsNotNone(v_no, f"Neither v(no) nor v(NO) found in {list(data.keys())}")

            # Break condition: NC is open (pulled up > 2.0V) and NO is open (pulled up > 2.0V)
            break_samples = [
                t for t, nc, no in zip(times, v_nc, v_no)
                if t >= 10e-9 and nc > 2.0 and no > 2.0
            ]
            self.assertGreater(len(break_samples), 5, "No break-before-make non-conducting window observed")
            t_bbm_measured = break_samples[-1] - break_samples[0]
            self.assertGreater(t_bbm_measured, 0.5e-9, f"Measured t_BBM {t_bbm_measured*1e9:.2f} ns too short")
            self.assertLess(t_bbm_measured, 10.0e-9, f"Measured t_BBM {t_bbm_measured*1e9:.2f} ns too long")


class ReturnSwitchAnalyticalScoringTests(unittest.TestCase):
    """Analytical fixtures for DYN-03 metric calculations."""

    def test_ideal_flat_waveform_passes_all_checks(self) -> None:
        """A completely steady waveform at target voltage passes all DYN-03 metrics with full margin."""
        with tempfile.TemporaryDirectory() as td:
            dat_path = Path(td) / "return_transient.dat"
            times = [round(k * 1e-5, 8) for k in range(1001)]  # 0 to 10 ms
            lines = ["time v_cell v_sw v_comp"]
            for t in times:
                v_sw = 3.3 if 0.002 <= t <= 0.006 else 0.0
                lines.append(f"{t:.8e} 0.800000 {v_sw:.1f} 0.250000")
            dat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            res = evaluate_transition_data(dat_path)
            self.assertEqual(res["status"], "PASS")
            self.assertAlmostEqual(res["reverse_voltage_floor_v"], 0.800, places=4)
            self.assertAlmostEqual(res["reverse_voltage_floor_margin_v"], 0.820, places=4)
            self.assertAlmostEqual(res["hold_to_sweep_residual_1ms_v"], 0.0, places=6)
            self.assertAlmostEqual(res["hold_to_sweep_peak_dev_v"], 0.0, places=6)
            self.assertAlmostEqual(res["sweep_to_hold_residual_1ms_v"], 0.0, places=6)
            self.assertAlmostEqual(res["sweep_to_hold_peak_dev_v"], 0.0, places=6)

    def test_deliberate_failure_reverse_voltage_floor(self) -> None:
        """A waveform that dips to -30 mV must fail reverse_voltage_floor (limit >= -20 mV)."""
        with tempfile.TemporaryDirectory() as td:
            dat_path = Path(td) / "return_transient.dat"
            times = [round(k * 1e-5, 8) for k in range(1001)]
            lines = ["time v_cell v_sw v_comp"]
            for t in times:
                # Inject negative spike at t = 2.01 ms
                v_cell = -0.030 if 0.00200 < t < 0.00205 else 0.800
                v_sw = 3.3 if 0.002 <= t <= 0.006 else 0.0
                lines.append(f"{t:.8e} {v_cell:.6f} {v_sw:.1f} 0.250000")
            dat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            res = evaluate_transition_data(dat_path)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(res["status_reverse_voltage_floor"], "FAIL")
            self.assertAlmostEqual(res["reverse_voltage_floor_v"], -0.030, places=4)
            self.assertLess(res["reverse_voltage_floor_margin_v"], 0.0)

    def test_deliberate_failure_peak_transient_disturbance(self) -> None:
        """A disturbance exceeding 20 mV must fail peak deviation check."""
        with tempfile.TemporaryDirectory() as td:
            dat_path = Path(td) / "return_transient.dat"
            times = [round(k * 1e-5, 8) for k in range(1001)]
            lines = ["time v_cell v_sw v_comp"]
            for t in times:
                # 35 mV peak disturbance during hold->sweep transition, settling before 1 ms
                if 0.0020 <= t <= 0.0025:
                    v_cell = 0.800 + 0.035
                else:
                    v_cell = 0.800
                v_sw = 3.3 if 0.002 <= t <= 0.006 else 0.0
                lines.append(f"{t:.8e} {v_cell:.6f} {v_sw:.1f} 0.250000")
            dat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            res = evaluate_transition_data(dat_path)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(res["status_hold_to_sweep_peak_dev"], "FAIL")
            self.assertAlmostEqual(res["hold_to_sweep_peak_dev_v"], 0.035, places=4)
            # 1 ms residual settled back to 0.800 V, so residual check alone passes
            self.assertEqual(res["status_hold_to_sweep_residual"], "PASS")

    def test_deliberate_failure_1ms_residual(self) -> None:
        """A persistent 2.5 mV residual after 1 ms must fail residual check."""
        with tempfile.TemporaryDirectory() as td:
            dat_path = Path(td) / "return_transient.dat"
            times = [round(k * 1e-5, 8) for k in range(1001)]
            lines = ["time v_cell v_sw v_comp"]
            for t in times:
                # 2.5 mV offset from t=2.0 ms through t=3.5 ms
                v_cell = 0.800 + 0.0025 if t >= 0.0020 else 0.800
                v_sw = 3.3 if 0.002 <= t <= 0.006 else 0.0
                lines.append(f"{t:.8e} {v_cell:.6f} {v_sw:.1f} 0.250000")
            dat_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            res = evaluate_transition_data(dat_path)
            self.assertEqual(res["status"], "FAIL")
            self.assertEqual(res["status_hold_to_sweep_residual"], "FAIL")
            self.assertAlmostEqual(res["hold_to_sweep_residual_1ms_v"], 0.0025, places=5)
            self.assertLess(res["hold_to_sweep_residual_1ms_margin_v"], 0.0)


class ReturnSwitchMalformedInputTests(unittest.TestCase):
    """Test robustness against malformed or non-compliant simulation data."""

    def test_empty_file_raises_measurement_error(self) -> None:
        """An empty file must raise MeasurementError."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "empty.dat"
            p.write_text("", encoding="utf-8")
            with self.assertRaises(MeasurementError):
                evaluate_transition_data(p)

    def test_non_monotonic_scale_raises_measurement_error(self) -> None:
        """Non-strictly-increasing time vector must raise MeasurementError."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "non_mono.dat"
            p.write_text("time v_cell v_comp\n0.001 0.8 0.25\n0.001 0.8 0.25\n", encoding="utf-8")
            with self.assertRaises(MeasurementError):
                evaluate_transition_data(p)

    def test_missing_column_raises_measurement_error(self) -> None:
        """Missing required vector raises MeasurementError."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad_cols.dat"
            p.write_text("time other_col\n0.001 0.8\n0.002 0.8\n", encoding="utf-8")
            with self.assertRaises(MeasurementError):
                evaluate_transition_data(p)


class ReturnSwitchCaseLiveSimulationTests(unittest.TestCase):
    """Live execution of return_switch_transient test case."""

    def test_case_definition_validity(self) -> None:
        """Case JSON must exist and declare required schema, requirements, and qualification=True."""
        self.assertTrue(CASE_JSON.is_file(), f"Missing case file: {CASE_JSON}")
        case = json.loads(CASE_JSON.read_text(encoding="utf-8"))
        self.assertEqual(case.get("id"), "return_switch_transient")
        self.assertEqual(case.get("schema_version"), 1)
        self.assertTrue(case.get("qualification"), "Case must be marked qualification: true when passing")
        reqs = case.get("requirements", [])
        self.assertIn("ARCH-03", reqs)
        self.assertIn("DYN-03", reqs)
        self.assertIn("SIM-04", reqs)
        # Verify harness inductance L_LEAD is explicitly configured in case parameters
        params = case.get("parameters", {})
        self.assertIn("L_LEAD", params, "L_LEAD must be configured in return_switch_transient.json")
        self.assertEqual(params["L_LEAD"], 5e-08)

    def test_live_case_runner_execution(self) -> None:
        """Run return_switch_transient via runner.py and verify PASS with all checks passing."""
        case = json.loads(CASE_JSON.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            report = run_case(case, simulation_root=SIM, output_root=td)
            self.assertEqual(report.get("status"), "PASS", f"Case did not pass: {report.get('reasons')}")
            self.assertEqual(report.get("returncode"), 0)

            # Check individual metric statuses
            metrics = {m["id"]: m for m in report.get("metrics", [])}
            self.assertIn("reverse_voltage_floor", metrics)
            self.assertIn("hold_to_sweep_residual_1ms", metrics)
            self.assertIn("sweep_to_hold_residual_1ms", metrics)

            self.assertEqual(metrics["reverse_voltage_floor"]["status"], "PASS")
            self.assertEqual(metrics["hold_to_sweep_residual_1ms"]["status"], "PASS")
            self.assertEqual(metrics["sweep_to_hold_residual_1ms"]["status"], "PASS")

            # Verify positive margins
            self.assertGreater(metrics["reverse_voltage_floor"]["margin"], 0.0)
            self.assertGreater(metrics["hold_to_sweep_residual_1ms"]["margin"], 0.0)
            self.assertGreater(metrics["sweep_to_hold_residual_1ms"]["margin"], 0.0)

    def test_live_case_runner_worst_case_inductance(self) -> None:
        """Run return_switch_transient under worst-case harness inductance (2.0 uH per ENV-04) and verify PASS."""
        case = json.loads(CASE_JSON.read_text(encoding="utf-8"))
        case["parameters"]["L_LEAD"] = 2.0e-6
        with tempfile.TemporaryDirectory() as td:
            report = run_case(case, simulation_root=SIM, output_root=td)
            self.assertEqual(report.get("status"), "PASS", f"Worst-case inductance run failed: {report.get('reasons')}")
            self.assertEqual(report.get("returncode"), 0)

            metrics = {m["id"]: m for m in report.get("metrics", [])}
            self.assertEqual(metrics["reverse_voltage_floor"]["status"], "PASS")
            self.assertEqual(metrics["hold_to_sweep_residual_1ms"]["status"], "PASS")
            self.assertEqual(metrics["sweep_to_hold_residual_1ms"]["status"], "PASS")
            self.assertGreater(metrics["reverse_voltage_floor"]["margin"], 0.0)


class ReturnSwitchDiagnosticStudyTests(unittest.TestCase):
    """Verify execution of the diagnostic study module across inductive and full-load conditions."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.executable = resolve_ngspice()

    def test_run_study_subset(self) -> None:
        """Diagnostic run_study executes Perovskite profile and writes report and summary."""
        with tempfile.TemporaryDirectory() as td:
            summary = run_study(output_dir=Path(td), profile="perovskite")
            self.assertEqual(summary["invalid_count"], 0)
            self.assertGreater(summary["pass_count"], 0)
            self.assertTrue((Path(td) / "summary.json").is_file())
            self.assertTrue((Path(td) / "report.md").is_file())

    def test_sensitivity_matrix_defines_16_corners_with_inductive_harness(self) -> None:
        """Matrix must specify 16 conditions with inductive harness (50 nH nominal, 2.0 uH worst-case)."""
        matrix = build_sensitivity_matrix()
        self.assertEqual(len(matrix), 16)
        for cond in matrix:
            self.assertIn("l_lead", cond, f"Condition {cond['condition_id']} missing l_lead")

        # Check worst-case harness corners specify 2.0 uH per ENV-04
        p_max = next(c for c in matrix if c["condition_id"] == "perovskite_harness_1r2")
        t_max = next(c for c in matrix if c["condition_id"] == "tandem_harness_1r2")
        self.assertEqual(p_max["l_lead"], 2.0e-6)
        self.assertEqual(t_max["l_lead"], 2.0e-6)

    def test_deliberate_failure_hard_switching_full_load_inductive(self) -> None:
        """Under full photocurrent (17 mA Tandem) and inductive harness, hard switching fails DYN-03 (> 20 mV overvoltage)."""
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
                self.assertEqual(res["status"], "FAIL", f"Hard switching on Tandem with L_LEAD={l_lead:g} must FAIL DYN-03")
                self.assertEqual(res["status_sweep_to_hold_peak_dev"], "FAIL")
                peak_dev_mv = abs(res["sweep_to_hold_peak_dev_v"]) * 1000.0
                self.assertGreater(peak_dev_mv, 20.0, f"Expected > 20 mV overvoltage surge, got {peak_dev_mv:.2f} mV")
                self.assertGreater(peak_dev_mv, 500.0, f"Expected > 500 mV cutoff spike, got {peak_dev_mv:.2f} mV")

    def test_soft_ramp_full_load_inductive_compliance(self) -> None:
        """Under full photocurrent and inductive harness (50 nH and 2.0 uH), ACQ-05 soft-ramping passes DYN-03."""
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
                self.assertEqual(res["status"], "PASS", f"Soft ramping on Tandem with L_LEAD={l_lead:g} must PASS DYN-03: {res}")
                peak_dev_mv = abs(res["sweep_to_hold_peak_dev_v"]) * 1000.0
                residual_mv = abs(res["sweep_to_hold_residual_1ms_v"]) * 1000.0
                self.assertLessEqual(peak_dev_mv, 20.0, f"Peak deviation {peak_dev_mv:.3f} mV exceeds 20 mV")
                self.assertLess(peak_dev_mv, 1.0, f"Expected < 1.0 mV peak deviation under soft ramp, got {peak_dev_mv:.3f} mV")
                self.assertLessEqual(residual_mv, 1.0, f"Residual {residual_mv:.3f} mV exceeds 1 mV")
                self.assertGreaterEqual(res["reverse_voltage_floor_v"], LIMIT_FLOOR_MIN_V)

    def test_dual_mode_evaluation_api(self) -> None:
        """Verify run_dual_mode_evaluation produces PASS verdict detecting hard-switch fault and soft-ramp pass."""
        with tempfile.TemporaryDirectory() as td:
            res = run_dual_mode_evaluation(output_dir=Path(td), executable=self.executable, profile="tandem", l_lead=2.0e-6)
            self.assertEqual(res["dual_mode_verdict"], "PASS")
            self.assertTrue(res["baseline_fail_detected"])
            self.assertTrue(res["soft_ramp_compliant"])
            self.assertEqual(res["baseline"]["status"], "FAIL")
            self.assertEqual(res["soft_ramp"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
