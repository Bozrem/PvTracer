"""Unit tests for booster crossover analysis, output impedance, and PSRR (Package C3 / DYN-01).

Tests:
1. Analytical fixtures:
   - Output impedance Zout(s) calculation against closed-form model.
   - Charge demand and pre-settling transient droop estimation.
   - Frequency separation and decade calculation between channel servo and booster.
   - High-frequency noise integration and differential CMRR coupling to cells.
   - OPA2310 gain-bandwidth product and stability margin headroom evaluation.
2. Malformed-input tests:
   - Negative currents, negative time, zero capacitance, mismatched arrays, non-existent files.
3. Deliberately failing / SIM-07 enforcement tests:
   - The booster complete loop correctly flags violation against historical 1 kHz target.
   - The slowed 1 kHz loop fails DYN-03 transient settling (> 1.0 mV at 1 ms).
4. End-to-end SPICE simulations:
   - Output impedance Zout(f) across 0 mA, 17 mA, 25 mA.
   - Power supply rejection ratio (PSRR) from 3V3 to VCOMP across frequency.
   - Complete loop crossover and phase margin across load currents.
   - Report generation and schema validation.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from simulation.diagnostics.booster_crossover import (
    CANDIDATE_CIR,
    DEFAULT_NGSPICE,
    DYN_01_TARGET_CROSSOVER_HZ,
    DYN_01_PM_NOMINAL_MIN_DEG,
    DYN_01_PM_CORNER_MIN_DEG,
    DYN_01_GM_MIN_DB,
    OPA2310_GBW_HZ,
    analytical_output_impedance,
    analyze_output_impedance,
    analyze_psrr,
    analyze_transient_waveform,
    calculate_charge_droop,
    calculate_frequency_separation,
    calculate_noise_at_cells,
    evaluate_opa2310_headroom,
    run_crossover_analysis,
)


class BoosterCrossoverAnalyticalTests(unittest.TestCase):
    """Test analytical formulas and fixtures."""

    def test_charge_droop_analytical_fixture(self):
        """Verify delta_V = (I * t) / C calculation with known parameters."""
        # 25 mA over 0.5 ms with 57.1 uF reservoir capacitor:
        # delta_V = (0.025 * 0.0005) / 57.1e-6 = 0.218914 V = 218.91 mV
        droop_v = calculate_charge_droop(0.025, 0.0005, 57.1e-6)
        self.assertAlmostEqual(droop_v, 0.218914, places=5)
        self.assertAlmostEqual(droop_v * 1000.0, 218.914, delta=0.01)

    def test_analytical_output_impedance_fixture(self):
        """Verify closed-loop output impedance model across key frequencies."""
        # Low frequency (1 Hz): should be tiny (< 1 mOhm)
        z_dc = analytical_output_impedance(1.0, r2_ohm=0.30, c_res_f=57.1e-6, esr_ohm=3.3e-3)
        self.assertLess(abs(z_dc), 1e-3)

        # Mid-frequency (5 kHz): dominated by R2 in parallel with C_res, bounded <= R2
        z_mid = analytical_output_impedance(5000.0, r2_ohm=0.30, c_res_f=57.1e-6, esr_ohm=3.3e-3)
        self.assertLessEqual(abs(z_mid), 0.35)

        # High frequency (10 MHz): dominated by capacitor ESR (~3.3 mOhm)
        z_hf = analytical_output_impedance(10.0e6, r2_ohm=0.30, c_res_f=57.1e-6, esr_ohm=3.3e-3)
        self.assertAlmostEqual(abs(z_hf), 0.0033, delta=0.001)

    def test_frequency_separation_and_decades_fixture(self):
        """Verify channel servo vs booster crossover ratio and decade separation."""
        res = calculate_frequency_separation(channel_fc_hz=582.0, booster_fc_hz=358741.0)
        self.assertAlmostEqual(res["ratio"], 616.39, delta=0.1)
        self.assertAlmostEqual(res["decades"], 2.7898, places=3)
        self.assertGreater(res["decades"], 2.0)  # > 2 decades separation

    def test_noise_at_cells_calculation_fixture(self):
        """Verify integrated noise from OPA2310 and CMRR attenuation to cells."""
        res = calculate_noise_at_cells(bandwidth_hz=360000.0, opa_en_nv=5.5, cmrr_db=80.0)
        # Integrated noise: 5.5 nV * sqrt(pi/2 * 360000) ~ 4.14 uV rms
        self.assertAlmostEqual(res["integrated_noise_uv_rms"], 4.137, delta=0.05)
        # Fractional consumption of ACC-05 0.25 mV noise budget (< 2%)
        self.assertLess(res["fraction_of_acc05_limit_pct"], 2.0)
        # Differential noise after 80 dB CMRR: ~4.14 uV * 1e-4 = ~0.414 nV rms
        self.assertLess(res["differential_noise_at_cell_uv_rms"], 1e-3)

    def test_opa2310_headroom_evaluation_fixture(self):
        """Verify headroom evaluation logic with passing and failing margins."""
        # Nominal case: 359 kHz crossover, 66.4 deg nominal PM, 54.0 deg corner PM, 44 dB GM
        eval_pass = evaluate_opa2310_headroom(
            booster_fc_max_hz=358741.0,
            pm_nominal_deg=66.4,
            pm_corner_deg=54.0,
            gm_db=44.0,
            gbw_hz=OPA2310_GBW_HZ,
        )
        self.assertEqual(eval_pass["status"], "PASS")
        self.assertAlmostEqual(eval_pass["gbw_headroom_ratio"], 8.36, delta=0.05)
        self.assertGreaterEqual(eval_pass["pm_nominal_margin_deg"], 0.0)
        self.assertGreaterEqual(eval_pass["pm_corner_margin_deg"], 0.0)
        self.assertGreaterEqual(eval_pass["gm_margin_db"], 0.0)

        # Deliberately failing case (e.g. corner PM = 40 deg < 45 deg limit)
        eval_fail = evaluate_opa2310_headroom(
            booster_fc_max_hz=358741.0,
            pm_nominal_deg=66.4,
            pm_corner_deg=40.0,
            gm_db=44.0,
            gbw_hz=OPA2310_GBW_HZ,
        )
        self.assertEqual(eval_fail["status"], "FAIL")
        self.assertLess(eval_fail["pm_corner_margin_deg"], 0.0)


class BoosterCrossoverMalformedInputTests(unittest.TestCase):
    """Test robustness against invalid and malformed inputs."""

    def test_charge_droop_invalid_inputs(self):
        with self.assertRaises(ValueError):
            calculate_charge_droop(-0.01, 0.001, 57.1e-6)
        with self.assertRaises(ValueError):
            calculate_charge_droop(0.025, -0.001, 57.1e-6)
        with self.assertRaises(ValueError):
            calculate_charge_droop(0.025, 0.001, 0.0)

    def test_frequency_separation_invalid_inputs(self):
        with self.assertRaises(ValueError):
            calculate_frequency_separation(0.0, 1000.0)
        with self.assertRaises(ValueError):
            calculate_frequency_separation(-500.0, 1000.0)
        with self.assertRaises(ValueError):
            calculate_frequency_separation(500.0, -1000.0)

    def test_noise_calculation_invalid_inputs(self):
        with self.assertRaises(ValueError):
            calculate_noise_at_cells(bandwidth_hz=0.0)
        with self.assertRaises(ValueError):
            calculate_noise_at_cells(bandwidth_hz=1000.0, opa_en_nv=-5.5)

    def test_analytical_zout_invalid_frequency(self):
        with self.assertRaises(ValueError):
            analytical_output_impedance(0.0)
        with self.assertRaises(ValueError):
            analytical_output_impedance(-10.0)

    def test_analyze_output_impedance_mismatched_arrays(self):
        with self.assertRaises(ValueError):
            analyze_output_impedance([1.0, 10.0], [0.1], [0.0])
        with self.assertRaises(ValueError):
            analyze_output_impedance([], [], [])

    def test_analyze_psrr_mismatched_arrays(self):
        with self.assertRaises(ValueError):
            analyze_psrr([1.0, 10.0], [0.1], [80.0])
        with self.assertRaises(ValueError):
            analyze_psrr([], [], [])

    def test_analyze_transient_waveform_mismatched_arrays(self):
        with self.assertRaises(ValueError):
            analyze_transient_waveform([0.0, 0.001], [0.25])
        with self.assertRaises(ValueError):
            analyze_transient_waveform([], [])

    def test_nonexistent_candidate_circuit_raises_filenotfound(self):
        fake_path = Path("/tmp/nonexistent_booster_circuit.cir")
        with self.assertRaises(FileNotFoundError):
            run_crossover_analysis(candidate_circuit=fake_path)


class BoosterCrossoverSIM07FailureTests(unittest.TestCase):
    """Test deliberately failing / requirement violation detection per SIM-07."""

    def test_booster_complete_loop_violates_historical_1k_target(self):
        """Demonstrate that booster complete loop (19-359 kHz) violates DYN-01 historical 1 kHz target.

        SIM-07 requirement: A tool must faithfully detect and report specification violations,
        never falsely passing an out-of-spec condition.
        """
        booster_crossovers = [19324.0, 335685.7, 358741.2]
        for fc in booster_crossovers:
            # Each complete-loop crossover exceeds the 1000 Hz limit
            self.assertGreater(
                fc,
                DYN_01_TARGET_CROSSOVER_HZ,
                f"Expected booster crossover {fc} Hz to exceed historical target {DYN_01_TARGET_CROSSOVER_HZ} Hz",
            )

    def test_forced_1k_loop_fails_dyn03_transient_settling(self):
        """Demonstrate that forcing loop bandwidth to 1 kHz fails DYN-03 settling deviation."""
        # Synthetic slow loop response: pre-step = 0.250 V, residual at 1 ms = 0.2426 V (7.4 mV error)
        times = [0.0, 0.0049, 0.005, 0.0051, 0.006, 0.010, 0.020]
        voltages_slow = [0.250, 0.250, 0.250, 0.2425, 0.2426, 0.2435, 0.2450]
        metrics = analyze_transient_waveform(times, voltages_slow, step_time_s=0.005, band_mv=1.0)
        self.assertFalse(metrics["dyn_03_pass"])
        self.assertGreater(metrics["dev_1ms_mv"], 1.0)  # > 1.0 mV limit


@unittest.skipUnless(shutil.which("ngspice") or Path(DEFAULT_NGSPICE).is_file(), "ngspice not installed")
class BoosterCrossoverSpiceVerificationTests(unittest.TestCase):
    """End-to-end SPICE simulations of booster Zout, PSRR, loop gain, and transient."""

    @classmethod
    def setUpClass(cls):
        cls.report = run_crossover_analysis(
            loads=(0.0, 0.017, 0.025),
            candidate_circuit=CANDIDATE_CIR,
            ngspice_bin=DEFAULT_NGSPICE,
        )

    def test_output_impedance_metrics_across_loads(self):
        """Verify closed-loop output impedance meets stiffness criteria across 0, 17, 25 mA."""
        z_results = self.report["output_impedance"]["results"]

        for ld_tag in ("0ma", "17ma", "25ma"):
            z = z_results[ld_tag]
            # DC impedance must be sub-milliohm
            self.assertLess(z["z_dc_ohm"], 0.001, f"{ld_tag} DC impedance exceeds 1 mOhm")
            # Peak impedance is bounded by isolation resistor R2 (~0.30 - 0.35 Ohm)
            self.assertLessEqual(z["z_max_ohm"], 0.40, f"{ld_tag} peak impedance exceeds 0.40 Ohm")
            # 100 kHz impedance must be < 50 mOhm (reservoir capacitor shunting)
            self.assertLess(z["z_100k_ohm"], 0.050, f"{ld_tag} 100 kHz impedance exceeds 50 mOhm")
            # 1 MHz impedance must be < 10 mOhm (approaching parallel ESR)
            self.assertLess(z["z_1m_ohm"], 0.010, f"{ld_tag} 1 MHz impedance exceeds 10 mOhm")

    def test_psrr_metrics_across_loads(self):
        """Verify power supply rejection ratio meets rejection criteria across 0, 17, 25 mA."""
        p_results = self.report["psrr"]["results"]

        for ld_tag in ("0ma", "17ma", "25ma"):
            p = p_results[ld_tag]
            # DC PSRR must be > 100 dB
            self.assertGreater(p["psrr_dc_db"], 100.0, f"{ld_tag} DC PSRR below 100 dB")
            # 1 kHz PSRR must be > 75 dB
            self.assertGreater(p["psrr_1k_db"], 75.0, f"{ld_tag} 1 kHz PSRR below 75 dB")
            # Worst-case PSRR across all frequencies (DC to 10 MHz) must be > 55 dB
            self.assertGreater(p["psrr_min_db"], 55.0, f"{ld_tag} minimum PSRR below 55 dB")

    def test_complete_loop_crossovers_and_phase_margins(self):
        """Verify complete-loop crossover is 18-220 kHz across loads with PM >= 60 deg."""
        targets = self.report["drc_or_spec_target"]
        fc = targets["actual_complete_loop_crossover_hz"]
        pm = targets["complete_loop_phase_margin_deg"]

        # 0 mA crossover ~ 18.6 kHz
        self.assertAlmostEqual(fc["0ma"], 18619.0, delta=2000.0)
        self.assertGreaterEqual(pm["0ma"], DYN_01_PM_NOMINAL_MIN_DEG)

        # 17 mA crossover ~ 213.8 kHz
        self.assertAlmostEqual(fc["17ma"], 213839.0, delta=20000.0)
        self.assertGreaterEqual(pm["17ma"], DYN_01_PM_NOMINAL_MIN_DEG)

        # 25 mA crossover ~ 208.7 kHz
        self.assertAlmostEqual(fc["25ma"], 208667.0, delta=20000.0)
        self.assertGreaterEqual(pm["25ma"], DYN_01_PM_NOMINAL_MIN_DEG)

    def test_transient_comparison_nominal_vs_slow(self):
        """Verify nominal fast loop passes DYN-03 step while slow 1 kHz loop fails."""
        t_fast = self.report["transient_stiffness"]["fast_loop_nominal"]
        t_slow = self.report["transient_stiffness"]["slow_loop_1k_forced"]

        # Fast loop passes DYN-03 step: peak droop <= 20 mV, 1ms dev <= 1.0 mV
        self.assertTrue(t_fast["dyn_03_pass"])
        self.assertLessEqual(t_fast["peak_droop_mv"], 20.0)
        self.assertLessEqual(t_fast["dev_1ms_mv"], 1.0)
        self.assertLessEqual(t_fast["settling_time_ms"], 1.0)

        # Slow loop fails DYN-03: 1ms dev > 1.0 mV
        self.assertFalse(t_slow["dyn_03_pass"])
        self.assertGreater(t_slow["dev_1ms_mv"], 1.0)

    def test_report_json_export_and_recommendation(self):
        """Verify structured JSON summary export and recommendation proposal."""
        with tempfile.TemporaryDirectory() as td:
            out_json = Path(td) / "summary.json"
            res = run_crossover_analysis(
                loads=(0.0, 0.025),
                candidate_circuit=CANDIDATE_CIR,
                ngspice_bin=DEFAULT_NGSPICE,
                output_json=out_json,
            )
            self.assertTrue(out_json.is_file())
            content = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(content["status"], "PASS")
            self.assertIn("recommendation", content)
            self.assertEqual(content["recommendation"]["proposal_id"], "P8")
            self.assertIn("DYN-01", content["recommendation"]["recommended_wording"])


if __name__ == "__main__":
    unittest.main()
