"""Unit tests pinning acceptance limits to authoritative requirements and proposals.

Rule 3 & 5 Compliance:
- Every value is pinned with comments citing the exact specification or proposal requirement ID.
- Conformance of types, bounds, and structures is strictly validated.
- Analytical fixtures, malformed inputs, and deliberately failing cases are included (SIM-07).
"""
from __future__ import annotations

import copy
import math
import unittest

from simulation.pvtracer_sim.screening.contracts import ContractError, normalize_experiment
from simulation.pvtracer_sim.screening.limits import (
    ACC_07_SCALING,
    CHANNELS,
    REQUIREMENT_LIMITS,
    build_experiment_limits,
    get_requirement_limit,
)
from simulation.pvtracer_sim.screening.metrics import evaluate_trace


class AcceptanceLimitsPinningTests(unittest.TestCase):
    """Pin every numerical acceptance limit with citation to docs/specification.md or proposals."""

    def test_acc_01_voltage_readout_limits(self) -> None:
        """ACC-01 (Specification Section 5):

        Acceptance limit: ±(0.2% × abs(true Vcell) + 1 mV), throughout electronics voltage range.
        ACC-07 (Specification Section 5): 75% simulation scaling factor.
        """
        acc01 = REQUIREMENT_LIMITS["ACC-01"]["parameters"]
        # ACC-01 relative allowance: 0.2% = 0.002
        self.assertEqual(acc01["relative_allowance"], 0.002)
        # ACC-01 absolute allowance: 1 mV = 0.001 V
        self.assertEqual(acc01["absolute_allowance_v"], 0.001)

        # ACC-07 scaled relative allowance: 0.75 * 0.002 = 0.0015 (0.15%)
        self.assertAlmostEqual(acc01["scaled_relative_allowance"], 0.0015, places=9)
        # ACC-07 scaled absolute allowance: 0.75 * 1 mV = 0.75 mV = 0.00075 V
        self.assertAlmostEqual(acc01["scaled_absolute_allowance_v"], 0.00075, places=9)

    def test_acc_02_current_readout_limits(self) -> None:
        """ACC-02 (Specification Section 5):

        Acceptance limit: ±(0.25% × abs(true Icell) + 0.2% × channel current full scale).
        ACC-07 (Specification Section 5): 75% simulation scaling factor.
        """
        acc02 = REQUIREMENT_LIMITS["ACC-02"]["parameters"]
        # ACC-02 relative allowance: 0.25% = 0.0025
        self.assertEqual(acc02["relative_allowance"], 0.0025)
        # ACC-02 absolute allowance: 0.2% of channel current full scale = 0.002
        self.assertEqual(acc02["absolute_fraction_of_full_scale"], 0.002)

        # ACC-07 scaled relative allowance: 0.75 * 0.0025 = 0.001875 (0.1875%)
        self.assertAlmostEqual(acc02["scaled_relative_allowance"], 0.001875, places=9)
        # ACC-07 scaled absolute allowance: 0.75 * 0.002 = 0.0015 (0.15%)
        self.assertAlmostEqual(acc02["scaled_absolute_fraction_of_full_scale"], 0.0015, places=9)

    def test_per_channel_full_scale_currents_configured_in_channels_json(self) -> None:
        """Per-channel full-scale currents configured in simulation/config/channels.json (IPH parameter)

        and Table 2.1 (stated maximum cell current):
        - Perovskite: 3.0 mA (0.003 A)
        - Tandem: 17.0 mA (0.017 A)
        - Silicon: 8.5 mA (0.0085 A)

        Electronics compliance range (Table 2.1):
        - Perovskite: 3.5 mA (0.0035 A)
        - Tandem: 20.0 mA (0.020 A)
        - Silicon: 10.0 mA (0.010 A)
        """
        # Perovskite
        p = CHANNELS["perovskite"]
        self.assertEqual(p["stated_max_current_a"], 0.003)  # 3.0 mA
        self.assertEqual(p["current_full_scale_a"], 0.003)
        self.assertEqual(p["electronics_current_max_a"], 0.0035)  # 3.5 mA
        self.assertEqual(p["stated_max_voltage_v"], 1.20)
        self.assertEqual(p["electronics_voltage_min_v"], 0.0)  # 0.0 V per Table 2.1 (Proposal P1)
        self.assertEqual(p["legacy_electronics_voltage_min_v"], -0.010)
        self.assertEqual(p["electronics_voltage_max_v"], 1.50)

        # Tandem
        t = CHANNELS["tandem"]
        self.assertEqual(t["stated_max_current_a"], 0.017)  # 17.0 mA
        self.assertEqual(t["current_full_scale_a"], 0.017)
        self.assertEqual(t["electronics_current_max_a"], 0.020)  # 20.0 mA
        self.assertEqual(t["stated_max_voltage_v"], 5.20)
        self.assertEqual(t["electronics_voltage_min_v"], 0.0)  # 0.0 V per Table 2.1 (Proposal P1)
        self.assertEqual(t["legacy_electronics_voltage_min_v"], -0.010)
        self.assertEqual(t["electronics_voltage_max_v"], 6.00)

        # Silicon
        s = CHANNELS["silicon"]
        self.assertEqual(s["stated_max_current_a"], 0.0085)  # 8.5 mA
        self.assertEqual(s["current_full_scale_a"], 0.0085)
        self.assertEqual(s["electronics_current_max_a"], 0.010)  # 10.0 mA
        self.assertEqual(s["stated_max_voltage_v"], 1.90)
        self.assertEqual(s["electronics_voltage_min_v"], 0.0)  # 0.0 V per Table 2.1 (Proposal P1)
        self.assertEqual(s["legacy_electronics_voltage_min_v"], -0.010)

    def test_acc_02_per_channel_derived_allowances(self) -> None:
        """ACC-02 absolute current allowances derived from configured full scale (channels.json):

        - Perovskite: 0.002 * 3.0 mA = 6.0 µA; 75% scaled = 4.5 µA (4.5e-6 A)
        - Tandem: 0.002 * 17.0 mA = 34.0 µA; 75% scaled = 25.5 µA (2.55e-5 A)
        - Silicon: 0.002 * 8.5 mA = 17.0 µA; 75% scaled = 12.75 µA (1.275e-5 A)

        Electronics range reference (Table 2.1):
        - Perovskite: 0.002 * 3.5 mA = 7.0 µA; 75% scaled = 5.25 µA (5.25e-6 A)
        - Tandem: 0.002 * 20.0 mA = 40.0 µA; 75% scaled = 30.0 µA (3.0e-5 A)
        - Silicon: 0.002 * 10.0 mA = 20.0 µA; 75% scaled = 15.0 µA (1.5e-5 A)
        """
        ch_acc02 = REQUIREMENT_LIMITS["ACC-02"]["parameters"]["per_channel"]

        # Perovskite
        p_ch = ch_acc02["perovskite"]
        self.assertAlmostEqual(p_ch["absolute_allowance_a"], 6.0e-6, places=12)
        self.assertAlmostEqual(p_ch["scaled_absolute_allowance_a"], 4.5e-6, places=12)
        self.assertAlmostEqual(p_ch["electronics_range_absolute_a"], 7.0e-6, places=12)
        self.assertAlmostEqual(p_ch["electronics_range_scaled_absolute_a"], 5.25e-6, places=12)

        # Tandem
        t_ch = ch_acc02["tandem"]
        self.assertAlmostEqual(t_ch["absolute_allowance_a"], 3.4e-5, places=12)
        self.assertAlmostEqual(t_ch["scaled_absolute_allowance_a"], 2.55e-5, places=12)
        self.assertAlmostEqual(t_ch["electronics_range_absolute_a"], 4.0e-5, places=12)
        self.assertAlmostEqual(t_ch["electronics_range_scaled_absolute_a"], 3.0e-5, places=12)

        # Silicon
        s_ch = ch_acc02["silicon"]
        self.assertAlmostEqual(s_ch["absolute_allowance_a"], 1.7e-5, places=12)
        self.assertAlmostEqual(s_ch["scaled_absolute_allowance_a"], 1.275e-5, places=12)
        self.assertAlmostEqual(s_ch["electronics_range_absolute_a"], 2.0e-5, places=12)
        self.assertAlmostEqual(s_ch["electronics_range_scaled_absolute_a"], 1.5e-5, places=12)

    def test_acc_03_command_to_terminal_limits(self) -> None:
        """ACC-03 (Specification Section 5):

        Acceptance limit: ±(0.2% × abs(Vcommand) + 5 mV).
        ACC-07 (Specification Section 5): 75% simulation scaling factor.
        """
        acc03 = REQUIREMENT_LIMITS["ACC-03"]["parameters"]
        # ACC-03 relative allowance: 0.2% = 0.002
        self.assertEqual(acc03["relative_allowance"], 0.002)
        # ACC-03 absolute allowance: 5 mV = 0.005 V
        self.assertEqual(acc03["absolute_allowance_v"], 0.005)

        # ACC-07 scaled relative allowance: 0.75 * 0.002 = 0.0015 (0.15%)
        self.assertAlmostEqual(acc03["scaled_relative_allowance"], 0.0015, places=9)
        # ACC-07 scaled absolute allowance: 0.75 * 5 mV = 3.75 mV = 0.00375 V
        self.assertAlmostEqual(acc03["scaled_absolute_allowance_v"], 0.00375, places=9)

    def test_acc_04_sweep_endpoint(self) -> None:
        """ACC-04 (Specification Section 5 / Proposal P1):

        Final command is 0.0 V; actual terminal voltage between 0.0 and +3.0 mV (0.003 V)
        at stated maximum current, and within ±5 mV at electronics full scale.
        Negative command (−10 mV) is eliminated per Proposal P1; reverse-voltage floor remains −20 mV.
        """
        acc04 = REQUIREMENT_LIMITS["ACC-04"]["parameters"]
        self.assertEqual(acc04["final_command_v"], 0.0)
        self.assertEqual(acc04["commands_v"], [0.0])
        self.assertEqual(acc04["legacy_commands_v"], [0.0, -0.010])
        self.assertEqual(acc04["terminal_voltage_at_zero_min_v"], 0.0)
        self.assertEqual(acc04["terminal_voltage_at_zero_max_v"], 0.003)
        self.assertEqual(acc04["terminal_bounds_at_zero_v"], [0.0, 0.003])
        self.assertAlmostEqual(acc04["scaled_terminal_voltage_at_zero_max_v"], 0.00225, places=9)
        self.assertEqual(acc04["max_terminal_error_v"], 0.005)
        self.assertAlmostEqual(acc04["scaled_max_terminal_error_v"], 0.00375, places=9)
        self.assertEqual(acc04["reverse_voltage_floor_v"], -0.020)
        self.assertTrue(acc04["no_negative_command_required"])
        self.assertEqual(acc04["isc_method"], "extrapolation")

    def test_acc_05_and_06_noise_and_error_accounting(self) -> None:
        """ACC-05 & ACC-06 (Specification Section 5):

        - ACC-05: std dev <= 0.25 mV (voltage), <= 0.05% of current full scale, >= 100 samples.
        - ACC-06: 3-sigma random noise reservation.
        """
        acc05 = REQUIREMENT_LIMITS["ACC-05"]["parameters"]
        self.assertEqual(acc05["voltage_std_max_v"], 0.00025)
        self.assertEqual(acc05["current_std_max_fraction"], 0.0005)
        self.assertEqual(acc05["min_samples"], 100)

        acc06 = REQUIREMENT_LIMITS["ACC-06"]["parameters"]
        self.assertEqual(acc06["random_noise_sigma"], 3.0)

    def test_acc_07_simulation_margin(self) -> None:
        """ACC-07 (Specification Section 5):

        Predicted bounded error plus three-sigma random error consumes <= 75% of limit;
        leaving 25% reserve for model/assembly uncertainty.
        """
        self.assertEqual(ACC_07_SCALING, 0.75)
        acc07 = REQUIREMENT_LIMITS["ACC-07"]["parameters"]
        self.assertEqual(acc07["scaling_factor"], 0.75)
        self.assertEqual(acc07["model_uncertainty_reserve"], 0.25)
        self.assertEqual(acc07["applies_to"], ["ACC-01", "ACC-02", "ACC-03", "ACC-04"])

    def test_dyn_01_stability(self) -> None:
        """DYN-01 (Specification Section 6 / Proposal P8):

        - Nominal phase margin: >= 60°
        - Corner phase margin: >= 45°
        - Gain margin: >= 10 dB
        - Design target crossover: <= 1 kHz (channel voltage servos)
        - Compliance booster complete loop: <= 500 kHz, nominal PM >= 60°, corner PM >= 45°, GM >= 10 dB
        """
        dyn01 = REQUIREMENT_LIMITS["DYN-01"]["parameters"]
        self.assertEqual(dyn01["nominal_phase_margin_min_deg"], 60.0)
        self.assertEqual(dyn01["corner_phase_margin_min_deg"], 45.0)
        self.assertEqual(dyn01["gain_margin_min_db"], 10.0)
        self.assertEqual(dyn01["target_crossover_max_hz"], 1000.0)
        self.assertEqual(dyn01["channel_servo_target_crossover_max_hz"], 1000.0)
        self.assertEqual(dyn01["booster_complete_loop_crossover_max_hz"], 500000.0)
        self.assertEqual(dyn01["booster_nominal_phase_margin_min_deg"], 60.0)
        self.assertEqual(dyn01["booster_corner_phase_margin_min_deg"], 45.0)
        self.assertEqual(dyn01["booster_gain_margin_min_db"], 10.0)

    def test_dyn_02_settling_definition(self) -> None:
        """DYN-02 (Specification Section 6):

        - Settling time limit: 1.0 ms (0.001 s)
        - Settling bands: ±0.5 mV terminal voltage, ±0.05% of current full scale
        - Per-channel current bands:
          - Perovskite: 0.0005 * 3.0 mA = 1.5 µA (1.5e-6 A)
          - Tandem: 0.0005 * 17.0 mA = 8.5 µA (8.5e-6 A)
          - Silicon: 0.0005 * 8.5 mA = 4.25 µA (4.25e-6 A)
        """
        dyn02 = REQUIREMENT_LIMITS["DYN-02"]["parameters"]
        self.assertEqual(dyn02["settling_time_limit_s"], 0.001)
        self.assertEqual(dyn02["terminal_voltage_band_v"], 0.0005)
        self.assertEqual(dyn02["current_band_fraction"], 0.0005)

        bands = dyn02["per_channel_current_band_a"]
        self.assertAlmostEqual(bands["perovskite"], 1.5e-6, places=12)
        self.assertAlmostEqual(bands["tandem"], 8.5e-6, places=12)
        self.assertAlmostEqual(bands["silicon"], 4.25e-6, places=12)

    def test_dyn_03_transient_limits(self) -> None:
        """DYN-03 (Specification Section 6):

        - Selected cell interval expanded by 20 mV (0.020 V)
        - Absolute reverse-voltage floor: −20 mV (−0.020 V)
        - Return-path transition peak terminal deviation: ≤20 mV (0.020 V)
        - Return-path transition settling deviation: ≤1 mV (0.001 V) within 1 ms (0.001 s)
        """
        dyn03 = REQUIREMENT_LIMITS["DYN-03"]["parameters"]
        self.assertEqual(dyn03["target_expansion_v"], 0.020)
        self.assertEqual(dyn03["reverse_voltage_floor_v"], -0.020)
        self.assertEqual(dyn03["return_transition_peak_deviation_v"], 0.020)
        self.assertEqual(dyn03["return_transition_settling_deviation_v"], 0.001)
        self.assertEqual(dyn03["return_transition_settling_time_s"], 0.001)

    def test_dyn_04_other_channel_disturbance(self) -> None:
        """DYN-04 (Specification Section 6):

        - Disturbance on victim remote Kelvin voltage: ≤5 mV (0.005 V) peak
        - Settled disturbance: ≤1 mV (0.001 V) from 1 ms (0.001 s) onward
        - Minimum observation time: ≥10 ms (0.010 s)
        - Step currents: 0↔17 mA (stated tandem), 0↔20 mA (electronics FS)
        """
        dyn04 = REQUIREMENT_LIMITS["DYN-04"]["parameters"]
        self.assertEqual(dyn04["peak_disturbance_v"], 0.005)
        self.assertEqual(dyn04["settled_disturbance_v"], 0.001)
        self.assertEqual(dyn04["settling_time_s"], 0.001)
        self.assertEqual(dyn04["observation_time_min_s"], 0.010)
        self.assertEqual(dyn04["test_step_current_stated_a"], 0.017)
        self.assertEqual(dyn04["test_step_current_electronics_a"], 0.020)

    def test_pwr_01_power_consumption(self) -> None:
        """PWR-01 & PWR-02 (Specification Section 7):

        - PWR-01 continuous hold: <50 mW (0.050 W)
        - PWR-01 single-channel sweep average: <100 mW (0.100 W)
        - PWR-01 8-channel hold budget target: ≤30 mW (0.030 W)
        - PWR-02 tandem rectangular bound: 88.4 mW (0.0884 W)
        - PWR-02 electronics FS fixture bound: 120 mW (0.120 W)
        """
        pwr01 = REQUIREMENT_LIMITS["PWR-01"]["parameters"]
        self.assertEqual(pwr01["continuous_hold_max_w"], 0.050)
        self.assertEqual(pwr01["sweep_average_max_w"], 0.100)
        self.assertEqual(pwr01["eight_channel_hold_target_w"], 0.030)

        pwr02 = REQUIREMENT_LIMITS["PWR-02"]["parameters"]
        self.assertEqual(pwr02["tandem_rectangular_power_bound_w"], 0.0884)
        self.assertEqual(pwr02["electronics_full_scale_fixture_bound_w"], 0.120)

    def test_working_assumption_proposal_p1(self) -> None:
        """Proposal P1 (Accepted working assumption, docs/spec-revision-proposal.md & docs/iteration-plan-2026-10-25.md):

        - Final command: 0 V (no negative command required)
        - Terminal voltage at 0 V: between 0 and +3 mV (0.0 to 0.003 V) at stated max current
        - Range starts at 0 V
        - Reverse voltage safety floor: −20 mV (−0.020 V) unchanged
        - Isc by extrapolation from lowest points
        - Flagged with source="proposal_P1"
        """
        p1 = REQUIREMENT_LIMITS["P1"]
        self.assertTrue(p1["is_proposal"])
        self.assertEqual(p1["source"], "proposal_P1")
        params = p1["parameters"]
        self.assertEqual(params["final_command_v"], 0.0)
        self.assertEqual(params["terminal_voltage_at_zero_min_v"], 0.0)
        self.assertEqual(params["terminal_voltage_at_zero_max_v"], 0.003)
        self.assertTrue(params["no_negative_command_required"])
        self.assertEqual(params["electronics_range_min_v"], 0.0)
        self.assertEqual(params["reverse_voltage_floor_v"], -0.020)
        self.assertEqual(params["isc_method"], "extrapolation")

    def test_working_assumption_proposal_p2(self) -> None:
        """Proposal P2 (Working assumption, docs/spec-revision-proposal.md):

        - Hold qualified from 50% of present open-circuit voltage (0.50 * Voc) to attainable voltage
        - Photocurrent range: 1% to 100% (0.01 to 1.0) of stated maximum
        - Old REG-01 +100 mV point recorded as informational
        - Flagged with source="proposal_P2"
        """
        p2 = REQUIREMENT_LIMITS["P2"]
        self.assertTrue(p2["is_proposal"])
        self.assertEqual(p2["source"], "proposal_P2")
        params = p2["parameters"]
        self.assertEqual(params["min_hold_fraction_of_voc"], 0.50)
        self.assertEqual(params["min_photocurrent_fraction"], 0.01)
        self.assertEqual(params["max_photocurrent_fraction"], 1.0)
        self.assertEqual(params["informational_hold_v"], 0.100)

    def test_reg_01_attainable_hold(self) -> None:
        """REG-01 (Specification Section 5 / Proposal P2):

        - Hold qualified from 50% of present open-circuit voltage (0.50 * Voc) to attainable voltage
        - Photocurrent range: 1% to 100% of stated maximum
        - Sink current: at least 1% of current full scale
        - Lower voltages report NOT_REGULATING
        - Legacy +100 mV point retained as informational
        """
        reg01 = REQUIREMENT_LIMITS["REG-01"]
        self.assertFalse(reg01["is_proposal"])
        params = reg01["parameters"]
        self.assertEqual(params["min_hold_fraction_of_voc"], 0.50)
        self.assertEqual(params["min_photocurrent_fraction"], 0.01)
        self.assertEqual(params["max_photocurrent_fraction"], 1.0)
        self.assertEqual(params["min_sink_current_fraction"], 0.01)
        self.assertEqual(params["informational_hold_v"], 0.100)
        self.assertEqual(params["below_min_hold_status"], "NOT_REGULATING")

    def test_reg_02_sweep_compliance(self) -> None:
        """REG-02 (Specification Section 5 / Proposal P1):

        - Verify 0.0 V through voltage full scale at 1%, 10%, 50%, 100% IFS
        - At least 50 mV compliance reserve
        """
        reg02 = REQUIREMENT_LIMITS["REG-02"]
        self.assertFalse(reg02["is_proposal"])
        params = reg02["parameters"]
        self.assertEqual(params["min_sweep_command_v"], 0.0)
        self.assertEqual(params["legacy_min_sweep_command_v"], -0.010)
        self.assertEqual(params["compliance_reserve_min_v"], 0.050)

    def test_acq_06_endpoint_interpretation(self) -> None:
        """ACQ-06 (Specification Section 6 / Proposal P1):

        - Isc by linear extrapolation to 0.0 V with uncertainty
        - Terminal voltage at final point between 0.0 and +3.0 mV (0.003 V)
        """
        acq06 = REQUIREMENT_LIMITS["ACQ-06"]
        self.assertFalse(acq06["is_proposal"])
        params = acq06["parameters"]
        self.assertEqual(params["isc_method"], "extrapolation")
        self.assertEqual(params["final_terminal_voltage_min_v"], 0.0)
        self.assertEqual(params["final_terminal_voltage_max_v"], 0.003)

    def test_acq_08_mppt_specification_limits(self) -> None:
        """ACQ-08 (Specification Section 6 / Proposal P3 / Package D4):

        - Perovskite step size: 5 mV (0.005 V)
        - Tandem step size: 20 mV (0.020 V)
        - Step settling rule: DYN-02 band
        - Baseline adaptive interval: 1.0 s
        - Fast mode interval: 100 ms (0.100 s)
        - Fast mode trigger threshold: 5% (0.05) current change
        - Dual-Rate Adaptive P&O or Incremental Conductance
        """
        acq08 = REQUIREMENT_LIMITS["ACQ-08"]
        self.assertFalse(acq08["is_proposal"])
        params = acq08["parameters"]
        self.assertEqual(params["perturbation_step_perovskite_v"], 0.005)
        self.assertEqual(params["perturbation_step_tandem_v"], 0.020)
        self.assertEqual(params["step_settling_rule"], "DYN-02")
        self.assertEqual(params["baseline_update_interval_s"], 1.0)
        self.assertEqual(params["fast_update_interval_s"], 0.100)
        self.assertEqual(params["fast_mode_trigger_current_change_fraction"], 0.05)
        self.assertEqual(params["dwell_samples_before_baseline_return"], 5)
        self.assertIn("dual_rate_adaptive_po", params["recommended_algorithms"])
        self.assertIn("incremental_conductance", params["recommended_algorithms"])

    def test_working_assumption_proposal_p3(self) -> None:
        """Proposal P3 (Formalized from Package D4 prototype, docs/notes/mppt_algorithm_prototype_d4.md):

        - Perovskite step size: 5 mV (0.005 V)
        - Tandem step size: 20 mV (0.020 V)
        - Step settling rule: DYN-02 band
        - Baseline adaptive interval: 1.0 s
        - Fast mode interval: 100 ms (0.100 s)
        - Fast mode trigger threshold: 5% (0.05) current change
        - Flagged with source="proposal_P3"
        """
        p3 = REQUIREMENT_LIMITS["P3"]
        self.assertTrue(p3["is_proposal"])
        self.assertEqual(p3["source"], "proposal_P3")
        params = p3["parameters"]
        self.assertEqual(params["perturbation_step_perovskite_v"], 0.005)
        self.assertEqual(params["perturbation_step_tandem_v"], 0.020)
        self.assertEqual(params["perturbation_step_max_v"], 0.020)
        self.assertEqual(params["step_settling_rule"], "DYN-02")
        self.assertEqual(params["baseline_update_interval_s"], 1.0)
        self.assertEqual(params["baseline_update_interval_max_s"], 1.0)
        self.assertEqual(params["fast_update_interval_s"], 0.100)
        self.assertEqual(params["fast_update_interval_max_s"], 0.100)
        self.assertEqual(params["fast_mode_trigger_current_change_fraction"], 0.05)

    def test_proposal_p8_booster_crossover_clarification(self) -> None:
        """Proposal P8 (Clarification formalized from Package C3 analysis, docs/notes/booster_crossover_analysis.md):

        - Channel servo loop crossover target: <= 1 kHz (1000 Hz)
        - Booster complete-loop crossover: <= 500 kHz (500000 Hz)
        - Booster nominal phase margin: >= 60°
        - Booster corner phase margin: >= 45°
        - Booster gain margin: >= 10 dB
        - Flagged with source="proposal_P8"
        """
        p8 = REQUIREMENT_LIMITS["P8"]
        self.assertTrue(p8["is_proposal"])
        self.assertEqual(p8["source"], "proposal_P8")
        params = p8["parameters"]
        self.assertEqual(params["channel_servo_target_crossover_max_hz"], 1000.0)
        self.assertEqual(params["booster_complete_loop_crossover_max_hz"], 500000.0)
        self.assertEqual(params["booster_nominal_phase_margin_min_deg"], 60.0)
        self.assertEqual(params["booster_corner_phase_margin_min_deg"], 45.0)
        self.assertEqual(params["booster_gain_margin_min_db"], 10.0)

    def test_working_assumption_proposal_p5(self) -> None:
        """Proposal P5 (Working assumption, docs/spec-revision-proposal.md):

        - Baseline: 60 points in 100 ms (~1.67 ms/pt)
        - Alternative relaxed: 40 points in 100 ms (~2.5 ms/pt)
        - Flagged with source="proposal_P5"
        """
        p5 = REQUIREMENT_LIMITS["P5"]
        self.assertTrue(p5["is_proposal"])
        self.assertEqual(p5["source"], "proposal_P5")
        params = p5["parameters"]
        self.assertEqual(params["baseline_points_count"], 60)
        self.assertEqual(params["baseline_duration_s"], 0.100)
        self.assertAlmostEqual(params["baseline_point_period_s"], 0.100 / 60, places=9)
        self.assertEqual(params["relaxed_points_alternative"], 40)
        self.assertAlmostEqual(params["relaxed_point_period_s"], 0.100 / 40, places=9)
        self.assertEqual(params["configurable_parameters"], ["point_count", "scan_rate", "direction"])


class RequirementRegistryIntegrityTests(unittest.TestCase):
    """Verify that all requirement IDs conform to expected types, bounds, and structures."""

    def test_all_requirements_have_mandatory_keys(self) -> None:
        required_keys = {"id", "title", "section", "source", "is_proposal", "description", "parameters"}
        for req_id, record in REQUIREMENT_LIMITS.items():
            with self.subTest(req_id=req_id):
                self.assertEqual(set(record.keys()) & required_keys, required_keys)
                self.assertEqual(record["id"], req_id)
                self.assertIsInstance(record["title"], str)
                self.assertIsInstance(record["source"], str)
                self.assertIsInstance(record["is_proposal"], bool)
                self.assertIsInstance(record["description"], str)
                self.assertIsInstance(record["parameters"], dict)

    def test_all_numerical_parameters_are_finite(self) -> None:
        def check_numbers(obj: object, path: str) -> None:
            if isinstance(obj, (int, float)) and not isinstance(obj, bool):
                self.assertTrue(math.isfinite(obj), f"{path} must be finite, got {obj}")
            elif isinstance(obj, dict):
                for k, v in obj.items():
                    check_numbers(v, f"{path}.{k}")
            elif isinstance(obj, list):
                for i, v in enumerate(obj):
                    check_numbers(v, f"{path}[{i}]")

        for req_id, record in REQUIREMENT_LIMITS.items():
            with self.subTest(req_id=req_id):
                check_numbers(record["parameters"], req_id)

    def test_proposal_flags_are_explicit_and_consistent(self) -> None:
        for req_id, record in REQUIREMENT_LIMITS.items():
            with self.subTest(req_id=req_id):
                if record["is_proposal"]:
                    self.assertTrue(
                        record["source"].startswith("proposal_"),
                        f"{req_id} proposal source must start with 'proposal_', got {record['source']!r}",
                    )
                else:
                    self.assertEqual(
                        record["source"],
                        "specification",
                        f"{req_id} non-proposal requirement source must be 'specification'",
                    )


class GetRequirementLimitTests(unittest.TestCase):
    """Test get_requirement_limit helper behavior and error handling."""

    def test_basic_lookup_and_case_insensitivity(self) -> None:
        acc01 = get_requirement_limit("ACC-01")
        self.assertEqual(acc01["id"], "ACC-01")
        self.assertEqual(get_requirement_limit("acc-01")["id"], "ACC-01")
        self.assertEqual(get_requirement_limit("acc01")["id"], "ACC-01")

    def test_proposal_aliases(self) -> None:
        for query in ("P1", "p1", "proposal_p1", "PROPOSAL_P1", "proposal-p1", "PROPOSAL-P1"):
            with self.subTest(query=query):
                res = get_requirement_limit(query)
                self.assertEqual(res["id"], "P1")
                self.assertEqual(res["source"], "proposal_P1")

        for query in ("P8", "p8", "proposal_p8", "PROPOSAL_P8", "proposal-p8", "PROPOSAL-P8"):
            with self.subTest(query=query):
                res = get_requirement_limit(query)
                self.assertEqual(res["id"], "P8")
                self.assertEqual(res["source"], "proposal_P8")

        for query in ("ACQ-08", "acq-08", "acq08", "mppt", "MPPT"):
            with self.subTest(query=query):
                res = get_requirement_limit(query)
                self.assertEqual(res["id"], "ACQ-08")
                self.assertEqual(res["source"], "specification")

    def test_channel_specialization(self) -> None:
        # ACC-02 specializes current full scale for perovskite vs tandem
        acc_p = get_requirement_limit("ACC-02", channel="perovskite")
        self.assertEqual(acc_p["channel"], "perovskite")
        self.assertAlmostEqual(acc_p["parameters"]["current_full_scale_a"], 0.003, places=9)
        self.assertAlmostEqual(acc_p["parameters"]["scaled_absolute_allowance_a"], 4.5e-6, places=12)

        acc_t = get_requirement_limit("ACC-02", channel="tandem")
        self.assertEqual(acc_t["channel"], "tandem")
        self.assertAlmostEqual(acc_t["parameters"]["current_full_scale_a"], 0.017, places=9)
        self.assertAlmostEqual(acc_t["parameters"]["scaled_absolute_allowance_a"], 2.55e-5, places=12)

        # DYN-02 specializes current band
        dyn_p = get_requirement_limit("DYN-02", channel="perovskite")
        self.assertAlmostEqual(dyn_p["channel_parameters"]["current_band_a"], 1.5e-6, places=12)

        # ACQ-08 and P3 specialize perturbation step for perovskite vs tandem
        for req_id in ("ACQ-08", "P3"):
            res_p = get_requirement_limit(req_id, channel="perovskite")
            self.assertEqual(res_p["channel"], "perovskite")
            self.assertAlmostEqual(res_p["parameters"]["perturbation_step_v"], 0.005, places=6)
            self.assertAlmostEqual(res_p["channel_parameters"]["perturbation_step_v"], 0.005, places=6)

            res_t = get_requirement_limit(req_id, channel="tandem")
            self.assertEqual(res_t["channel"], "tandem")
            self.assertAlmostEqual(res_t["parameters"]["perturbation_step_v"], 0.020, places=6)
            self.assertAlmostEqual(res_t["channel_parameters"]["perturbation_step_v"], 0.020, places=6)

    def test_immutability_of_registry(self) -> None:
        res = get_requirement_limit("ACC-01")
        res["parameters"]["relative_allowance"] = 999.0
        # Check that original in registry is unaffected
        self.assertEqual(REQUIREMENT_LIMITS["ACC-01"]["parameters"]["relative_allowance"], 0.002)

    def test_unknown_requirement_raises_key_error(self) -> None:
        with self.assertRaises(KeyError) as ctx:
            get_requirement_limit("ACC-999")
        self.assertIn("ACC-999", str(ctx.exception))

    def test_unknown_channel_raises_value_error(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            get_requirement_limit("ACC-01", channel="unknown_channel")
        self.assertIn("unknown_channel", str(ctx.exception))


class BuildExperimentLimitsTests(unittest.TestCase):
    """Test build_experiment_limits helper for constructing standard experiment limits."""

    def _wrap_in_experiment(self, limits: dict) -> dict:
        return {
            "schema_version": 1,
            "id": "contract_check",
            "adapter": "pvtracer-perovskite",
            "source": {"isc_a": 0.003, "resistance_ohm": 400.0},
            "protocol": {
                "commands_v": [0.1, 0.4],
                "point_period_s": 0.08,
                "transition_s": 0.01,
                "sample_offsets_s": [0.02],
            },
            "conditions": [{
                "id": "room",
                "temperature_c": 25,
                "supply_v": 3.3,
                "settle_s": 0.02,
                "max_timestep_s": 0.0002,
            }],
            "limits": limits,
        }

    def test_perovskite_limits_conform_to_contract_schema(self) -> None:
        limits = build_experiment_limits("perovskite", terminal_min_v=-0.01, terminal_max_v=0.45)
        # Verify schema validity through normalize_experiment
        normalized = normalize_experiment(self._wrap_in_experiment(limits))
        self.assertIn("limits", normalized)
        # Pin values: 75% scaled ACC-01/02/03
        self.assertAlmostEqual(limits["voltage_readout_v"]["absolute"], 0.00075, places=9)
        self.assertAlmostEqual(limits["voltage_readout_v"]["relative"], 0.0015, places=9)
        self.assertAlmostEqual(limits["current_readout_a"]["absolute"], 4.5e-6, places=12)
        self.assertAlmostEqual(limits["current_readout_a"]["relative"], 0.001875, places=9)
        self.assertAlmostEqual(limits["command_v"]["absolute"], 0.00375, places=9)
        self.assertAlmostEqual(limits["command_v"]["relative"], 0.0015, places=9)
        self.assertEqual(limits["terminal_min_v"], -0.01)
        self.assertEqual(limits["terminal_max_v"], 0.45)

    def test_tandem_limits_conform_to_contract_schema(self) -> None:
        limits = build_experiment_limits("tandem", terminal_min_v=-0.01, terminal_max_v=1.05)
        exp = self._wrap_in_experiment(limits)
        exp["adapter"] = "pvtracer-tandem"
        exp["source"]["isc_a"] = 0.017
        normalized = normalize_experiment(exp)
        self.assertIn("limits", normalized)
        # Tandem current full scale is 17.0 mA: 0.75 * 0.002 * 0.017 = 2.55e-5 A
        self.assertAlmostEqual(limits["current_readout_a"]["absolute"], 2.55e-5, places=12)
        self.assertAlmostEqual(limits["current_readout_a"]["relative"], 0.001875, places=9)
        self.assertEqual(limits["terminal_min_v"], -0.01)
        self.assertEqual(limits["terminal_max_v"], 1.05)

    def test_electronics_range_full_scale_basis_option(self) -> None:
        p_elec = build_experiment_limits("perovskite", full_scale_basis="electronics_range")
        # 0.75 * 0.002 * 0.0035 = 5.25e-6 A
        self.assertAlmostEqual(p_elec["current_readout_a"]["absolute"], 5.25e-6, places=12)

        t_elec = build_experiment_limits("tandem", full_scale_basis="electronics_range")
        # 0.75 * 0.002 * 0.020 = 3.0e-5 A
        self.assertAlmostEqual(t_elec["current_readout_a"]["absolute"], 3.0e-5, places=12)

    def test_unscaled_margin_option(self) -> None:
        unscaled = build_experiment_limits("perovskite", use_scaled_margin=False)
        # Unscaled ACC-01: 1 mV, 0.2%
        self.assertAlmostEqual(unscaled["voltage_readout_v"]["absolute"], 0.001, places=9)
        self.assertAlmostEqual(unscaled["voltage_readout_v"]["relative"], 0.002, places=9)
        # Unscaled ACC-02: 0.002 * 3.0 mA = 6.0 µA
        self.assertAlmostEqual(unscaled["current_readout_a"]["absolute"], 6.0e-6, places=12)
        self.assertAlmostEqual(unscaled["current_readout_a"]["relative"], 0.0025, places=9)
        # Unscaled ACC-03: 5 mV, 0.2%
        self.assertAlmostEqual(unscaled["command_v"]["absolute"], 0.005, places=9)
        self.assertAlmostEqual(unscaled["command_v"]["relative"], 0.002, places=9)

    def test_proposal_limits_flag_controls_default_terminal_min(self) -> None:
        with_proposal = build_experiment_limits("perovskite", include_proposal_limits=True)
        # Proposal P1 starts at 0.0 V
        self.assertEqual(with_proposal["terminal_min_v"], 0.0)

        without_proposal = build_experiment_limits("perovskite", include_proposal_limits=False)
        # Baseline Table 2.1 starts at -10 mV
        self.assertEqual(without_proposal["terminal_min_v"], -0.010)

    def test_include_settling_and_raw_readouts(self) -> None:
        full = build_experiment_limits("perovskite", include_settling=True, include_raw=True)
        self.assertIn("settling_band_v", full)
        self.assertIn("settling_limit_s", full)
        self.assertEqual(full["settling_band_v"], 0.0005)  # 0.5 mV from DYN-02
        self.assertEqual(full["settling_limit_s"], 0.001)  # 1 ms from DYN-02
        self.assertIn("raw_voltage_readout_v", full)
        self.assertIn("raw_current_readout_a", full)
        self.assertEqual(full["raw_voltage_readout_v"], full["voltage_readout_v"])
        self.assertEqual(full["raw_current_readout_a"], full["current_readout_a"])

    def test_malformed_inputs_raise_errors(self) -> None:
        with self.assertRaises(ValueError):
            build_experiment_limits("nonexistent_profile")
        with self.assertRaises(ValueError):
            build_experiment_limits("perovskite", full_scale_basis="invalid_basis")

    def test_deliberate_failure_exceeding_table_limits_caught(self) -> None:
        """SIM-07 requirement: Every metric or tool needs a deliberately failing case that it must catch."""
        limits = build_experiment_limits("perovskite", terminal_min_v=-0.01, terminal_max_v=0.45)
        exp = self._wrap_in_experiment(limits)

        # Inject error exceeding the 4.5 µA current limit
        schedule = {
            "points": [{
                "index": 0,
                "command_v": 0.1,
                "step_at_s": 0.0,
                "sample_times_s": [0.02],
                "observation_end_s": 0.08,
            }],
            "stop_s": 0.08,
        }
        # True current is 2.0 mA, reported current has 10 µA error (exceeding 4.5 µA + 0.1875% * 2 mA = 8.25 µA limit)
        data = {
            "time": [0.0, 0.02, 0.08],
            "truth_v": [0.1, 0.1, 0.1],
            "truth_i": [0.002, 0.002, 0.002],
            "reported_v": [0.1, 0.1, 0.1],
            "reported_i": [0.002, 0.002015, 0.002],  # 15 µA error > limit
            "command_v": [0.1, 0.1, 0.1],
        }
        condition = {"max_timestep_s": 0.1}
        result = evaluate_trace(exp, condition, schedule, data)
        current_metric = next(m for m in result["metrics"] if m["id"] == "current_readout_a")
        self.assertEqual(current_metric["status"], "FAIL")
        self.assertEqual(result["status"], "FAIL")


class MigratedExperimentFilesMatchTableTests(unittest.TestCase):
    """Verify that existing experiment JSON files match limits generated from the shared table."""

    def _load_exp(self, name: str) -> dict:
        import json
        from pathlib import Path
        exp_path = Path(__file__).resolve().parents[1] / "screening" / "experiments" / name
        return json.loads(exp_path.read_text(encoding="utf-8"))

    def test_perovskite_nominal_sweep_matches_table(self) -> None:
        data = self._load_exp("perovskite_nominal_sweep.json")
        expected_limits = build_experiment_limits("perovskite", terminal_min_v=-0.01, terminal_max_v=0.45)
        self.assertEqual(data["limits"], expected_limits)

    def test_perovskite_nominal_hold_matches_table(self) -> None:
        data = self._load_exp("perovskite_nominal_hold.json")
        expected_limits = build_experiment_limits("perovskite", terminal_min_v=-0.01, terminal_max_v=0.45)
        self.assertEqual(data["limits"], expected_limits)

    def test_tandem_nominal_sweep_matches_table(self) -> None:
        data = self._load_exp("tandem_nominal_sweep.json")
        expected_limits = build_experiment_limits("tandem", terminal_min_v=-0.01, terminal_max_v=1.05)
        self.assertEqual(data["limits"], expected_limits)

    def test_tandem_nominal_hold_matches_table(self) -> None:
        data = self._load_exp("tandem_nominal_hold.json")
        expected_limits = build_experiment_limits("tandem", terminal_min_v=-0.01, terminal_max_v=1.05)
        self.assertEqual(data["limits"], expected_limits)

    def test_perovskite_finite_transient_matches_table(self) -> None:
        data = self._load_exp("perovskite_finite_transient.json")
        expected_limits = build_experiment_limits(
            "perovskite",
            include_settling=True,
            include_raw=True,
            terminal_min_v=0.33,
            terminal_max_v=0.42,
        )
        self.assertEqual(data["limits"], expected_limits)

