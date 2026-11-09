"""Authoritative acceptance limits and screening thresholds registry.

Traceability:
- Authoritative baseline: docs/specification.md (Revision 2, dated 27 October 2026)
- Revision proposals: docs/spec-revision-proposal.md (Proposals P1–P8)
- Iteration plan: docs/iteration-plan-2026-10-25.md (dated 25 October 2026)
- Prototype notes: docs/notes/mppt_algorithm_prototype_d4.md, docs/notes/booster_crossover_analysis.md

Every acceptance limit is keyed by requirement ID or proposal ID.
"""
from __future__ import annotations

import copy
from typing import Any

# ACC-07: 75% simulation scaling factor leaving 25% reserve for model/assembly uncertainty
ACC_07_SCALING: float = 0.75

# Per-channel physical and electronics parameters
CHANNELS: dict[str, dict[str, Any]] = {
    "perovskite": {
        "name": "perovskite",
        # Stated maximum cell current from cell-ranges.json & Table 2.1; configured as IPH in channels.json
        "stated_max_current_a": 0.003,  # 3.0 mA
        "current_full_scale_a": 0.003,  # channels.json configured current
        # Stated maximum cell voltage from cell-ranges.json & Table 2.1
        "stated_max_voltage_v": 1.20,
        # Electronics compliance test range from Table 2.1 (updated per Proposal P1 accepted baseline)
        "electronics_current_max_a": 0.0035,  # 3.5 mA
        "electronics_voltage_min_v": 0.0,  # 0.0 V (Spec Rev 2 Table 2.1; formerly -10 mV)
        "legacy_electronics_voltage_min_v": -0.010,  # -10 mV (Spec Rev 1)
        "electronics_voltage_max_v": 1.50,
        "nominal_rshunt_ohm": 3.01,
        "nominal_gain": 1.3988,
    },
    "tandem": {
        "name": "tandem",
        # Stated maximum cell current from cell-ranges.json & Table 2.1; configured as IPH in channels.json
        "stated_max_current_a": 0.017,  # 17.0 mA
        "current_full_scale_a": 0.017,  # channels.json configured current
        # Stated maximum cell voltage from cell-ranges.json & Table 2.1
        "stated_max_voltage_v": 5.20,
        # Electronics compliance test range from Table 2.1 (updated per Proposal P1 accepted baseline)
        "electronics_current_max_a": 0.020,  # 20.0 mA
        "electronics_voltage_min_v": 0.0,  # 0.0 V (Spec Rev 2 Table 2.1; formerly -10 mV)
        "legacy_electronics_voltage_min_v": -0.010,  # -10 mV (Spec Rev 1)
        "electronics_voltage_max_v": 6.00,
        "nominal_rshunt_ohm": 0.511,
        "nominal_gain": 0.3487,
    },
    "silicon": {
        "name": "silicon",
        # Stated maximum cell current from cell-ranges.json & Table 2.1; configured as IPH in channels.json
        "stated_max_current_a": 0.0085,  # 8.5 mA
        "current_full_scale_a": 0.0085,  # channels.json configured current
        # Stated maximum cell voltage from cell-ranges.json & Table 2.1
        "stated_max_voltage_v": 1.90,
        # Electronics compliance test range from Table 2.1 (updated per Proposal P1 accepted baseline)
        "electronics_current_max_a": 0.010,  # 10.0 mA
        "electronics_voltage_min_v": 0.0,  # 0.0 V (Spec Rev 2 Table 2.1; formerly -10 mV)
        "legacy_electronics_voltage_min_v": -0.010,  # -10 mV (Spec Rev 1)
        "electronics_voltage_max_v": 2.20,
        "nominal_rshunt_ohm": 1.07,
        "nominal_gain": 0.9519,
    },
}

REQUIREMENT_LIMITS: dict[str, dict[str, Any]] = {
    "ACC-01": {
        "id": "ACC-01",
        "title": "Voltage readout error",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "±(0.2% × abs(true Vcell) + 1 mV), throughout electronics voltage range",
        "parameters": {
            "relative_allowance": 0.002,  # 0.2%
            "absolute_allowance_v": 0.001,  # 1 mV
            "scaled_relative_allowance": 0.0015,  # 0.75 * 0.002
            "scaled_absolute_allowance_v": 0.00075,  # 0.75 * 0.001 V
            "formula": "abs(error_v) <= 0.002 * abs(v_true) + 0.001",
            "scaled_formula": "abs(error_v) <= 0.0015 * abs(v_true) + 0.00075",
        },
    },
    "ACC-02": {
        "id": "ACC-02",
        "title": "Total cell-current readout error",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "±(0.25% × abs(true Icell) + 0.2% × channel current full scale), from zero to full scale",
        "parameters": {
            "relative_allowance": 0.0025,  # 0.25%
            "absolute_fraction_of_full_scale": 0.002,  # 0.2% of channel current full scale
            "scaled_relative_allowance": 0.001875,  # 0.75 * 0.0025
            "scaled_absolute_fraction_of_full_scale": 0.0015,  # 0.75 * 0.002
            "formula": "abs(error_a) <= 0.0025 * abs(i_true) + 0.002 * i_full_scale",
            "scaled_formula": "abs(error_a) <= 0.001875 * abs(i_true) + 0.0015 * i_full_scale",
            "per_channel": {
                "perovskite": {
                    "current_full_scale_a": 0.003,
                    "absolute_allowance_a": 6.0e-6,  # 0.002 * 0.003
                    "scaled_absolute_allowance_a": 4.5e-6,  # 0.75 * 6.0e-6
                    "electronics_range_full_scale_a": 0.0035,
                    "electronics_range_absolute_a": 7.0e-6,  # 0.002 * 0.0035
                    "electronics_range_scaled_absolute_a": 5.25e-6,  # 0.75 * 7.0e-6
                },
                "tandem": {
                    "current_full_scale_a": 0.017,
                    "absolute_allowance_a": 3.4e-5,  # 0.002 * 0.017
                    "scaled_absolute_allowance_a": 2.55e-5,  # 0.75 * 3.4e-5
                    "electronics_range_full_scale_a": 0.020,
                    "electronics_range_absolute_a": 4.0e-5,  # 0.002 * 0.020
                    "electronics_range_scaled_absolute_a": 3.0e-5,  # 0.75 * 4.0e-5
                },
                "silicon": {
                    "current_full_scale_a": 0.0085,
                    "absolute_allowance_a": 1.7e-5,  # 0.002 * 0.0085
                    "scaled_absolute_allowance_a": 1.275e-5,  # 0.75 * 1.7e-5
                    "electronics_range_full_scale_a": 0.010,
                    "electronics_range_absolute_a": 2.0e-5,  # 0.002 * 0.010
                    "electronics_range_scaled_absolute_a": 1.5e-5,  # 0.75 * 2.0e-5
                },
            },
        },
    },
    "ACC-03": {
        "id": "ACC-03",
        "title": "Command-to-terminal error where regulation is attainable",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "±(0.2% × abs(Vcommand) + 5 mV)",
        "parameters": {
            "relative_allowance": 0.002,  # 0.2%
            "absolute_allowance_v": 0.005,  # 5 mV
            "scaled_relative_allowance": 0.0015,  # 0.75 * 0.002
            "scaled_absolute_allowance_v": 0.00375,  # 0.75 * 0.005 V
            "formula": "abs(error_v) <= 0.002 * abs(v_command) + 0.005",
            "scaled_formula": "abs(error_v) <= 0.0015 * abs(v_command) + 0.00375",
        },
    },
    "ACC-04": {
        "id": "ACC-04",
        "title": "Sweep endpoint",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "Final command is 0 V; actual terminal voltage shall be between 0.0 and +3.0 mV at stated maximum current, and within ±5 mV at electronics full scale. Reverse-voltage floor remains −20 mV.",
        "parameters": {
            "final_command_v": 0.0,
            "commands_v": [0.0],
            "legacy_commands_v": [0.0, -0.010],
            "terminal_voltage_at_zero_min_v": 0.0,
            "terminal_voltage_at_zero_max_v": 0.003,  # +3.0 mV at stated max current
            "scaled_terminal_voltage_at_zero_max_v": 0.00225,  # 0.75 * 3.0 mV (ACC-07)
            "terminal_bounds_at_zero_v": [0.0, 0.003],
            "max_terminal_error_v": 0.005,  # ±5 mV at electronics full scale
            "scaled_max_terminal_error_v": 0.00375,  # 0.75 * 5 mV
            "reverse_voltage_floor_v": -0.020,
            "no_negative_command_required": True,
            "isc_method": "extrapolation",
        },
    },
    "ACC-05": {
        "id": "ACC-05",
        "title": "Repeated-point noise",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "Standard deviation ≤0.25 mV in reported voltage and ≤0.05% of current full scale over ≥100 repeated samples",
        "parameters": {
            "voltage_std_max_v": 0.00025,  # 0.25 mV
            "current_std_max_fraction": 0.0005,  # 0.05% of IFS
            "min_samples": 100,
        },
    },
    "ACC-06": {
        "id": "ACC-06",
        "title": "Total error accounting",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "Reserve three standard deviations for random measurement noise in the error budget",
        "parameters": {
            "random_noise_sigma": 3.0,
        },
    },
    "ACC-07": {
        "id": "ACC-07",
        "title": "Simulation margin",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "Predicted bounded error plus three-sigma random error shall consume no more than 75% of each ACC-01 through ACC-04 limit, leaving 25% for model/assembly uncertainty",
        "parameters": {
            "scaling_factor": 0.75,
            "model_uncertainty_reserve": 0.25,
            "applies_to": ["ACC-01", "ACC-02", "ACC-03", "ACC-04"],
        },
    },
    "DYN-01": {
        "id": "DYN-01",
        "title": "Stability",
        "section": "6",
        "source": "specification",
        "is_proposal": False,
        "description": "Nominal phase margin ≥60°; corner phase margin ≥45° and gain margin ≥10 dB. Channel servo crossover target ≤1 kHz; compliance booster complete-loop crossover ≤500 kHz.",
        "parameters": {
            "nominal_phase_margin_min_deg": 60.0,
            "corner_phase_margin_min_deg": 45.0,
            "gain_margin_min_db": 10.0,
            "target_crossover_max_hz": 1000.0,
            "channel_servo_target_crossover_max_hz": 1000.0,
            "booster_complete_loop_crossover_max_hz": 500000.0,  # ≤500 kHz per Proposal P8
            "booster_nominal_phase_margin_min_deg": 60.0,
            "booster_corner_phase_margin_min_deg": 45.0,
            "booster_gain_margin_min_db": 10.0,
        },
    },
    "DYN-02": {
        "id": "DYN-02",
        "title": "Settling definition",
        "section": "6",
        "source": "specification",
        "is_proposal": False,
        "description": "Enter settled band within 1.0 ms of DAC update. Bands are ±0.5 mV terminal voltage and ±0.05% of current full scale relative to settled response.",
        "parameters": {
            "settling_time_limit_s": 0.001,  # 1.0 ms
            "terminal_voltage_band_v": 0.0005,  # ±0.5 mV
            "current_band_fraction": 0.0005,  # ±0.05% of current full scale
            "per_channel_current_band_a": {
                "perovskite": 1.5e-6,  # 0.0005 * 0.003
                "tandem": 8.5e-6,      # 0.0005 * 0.017
                "silicon": 4.25e-6,    # 0.0005 * 0.0085
            },
        },
    },
    "DYN-03": {
        "id": "DYN-03",
        "title": "Transient limits",
        "section": "6",
        "source": "specification",
        "is_proposal": False,
        "description": "Cell terminal voltage within old/new targets expanded by 20 mV; absolute reverse-voltage floor of −20 mV. Return transition peak deviation ≤20 mV and settles to within 1 mV within 1 ms.",
        "parameters": {
            "target_expansion_v": 0.020,  # 20 mV
            "reverse_voltage_floor_v": -0.020,  # -20 mV
            "return_transition_peak_deviation_v": 0.020,  # 20 mV
            "return_transition_settling_deviation_v": 0.001,  # 1 mV
            "return_transition_settling_time_s": 0.001,  # 1 ms
        },
    },
    "DYN-04": {
        "id": "DYN-04",
        "title": "Other-channel disturbance",
        "section": "6",
        "source": "specification",
        "is_proposal": False,
        "description": "Remote Kelvin voltage disturbance on victim channel ≤5 mV peak and ≤1 mV from 1 ms onward (or max(1.0 mV, 0.05% Vterm) for high-voltage channels), for tandem load step 0↔17 mA (stated) or 0↔20 mA (electronics FS). Observation ≥10 ms.",
        "parameters": {
            "peak_disturbance_v": 0.005,  # 5 mV
            "settled_disturbance_v": 0.001,  # 1 mV baseline / default
            "settled_relative_fraction": 0.0005,  # 0.05% of V_term for high-voltage channels
            "settling_time_s": 0.001,  # 1 ms
            "observation_time_min_s": 0.010,  # 10 ms
            "test_step_current_stated_a": 0.017,  # 17 mA
            "test_step_current_electronics_a": 0.020,  # 20 mA
            "formula": "abs(residual_v) <= max(0.001, 0.0005 * v_term)",
            "per_channel_settled_disturbance_v": {
                "perovskite": 0.001,  # max(1.0 mV, 0.05% * 1.20 V = 0.6 mV) = 1.0 mV
                "silicon": 0.001,     # max(1.0 mV, 0.05% * 1.90 V = 0.95 mV) = 1.0 mV
                "tandem": 0.0026,     # max(1.0 mV, 0.05% * 5.20 V = 2.60 mV) = 2.60 mV (at 4.471 V MPP, 2.24 mV)
            },
        },
    },
    "PWR-01": {
        "id": "PWR-01",
        "title": "Normal consumption",
        "section": "7",
        "source": "specification",
        "is_proposal": False,
        "description": "Total payload input power <50 mW in continuous hold and <100 mW averaged over single-channel sweep at stated maximum current. Eight-channel hold budget target ≤30 mW.",
        "parameters": {
            "continuous_hold_max_w": 0.050,  # < 50 mW
            "sweep_average_max_w": 0.100,  # < 100 mW
            "eight_channel_hold_target_w": 0.030,  # ≤ 30 mW
        },
    },
    "PWR-02": {
        "id": "PWR-02",
        "title": "Extended operation",
        "section": "7",
        "source": "specification",
        "is_proposal": False,
        "description": "Tandem rectangular power bound 88.4 mW; electronics full-scale fixture bound 120 mW.",
        "parameters": {
            "tandem_rectangular_power_bound_w": 0.0884,  # 88.4 mW (5.2 V * 17 mA)
            "electronics_full_scale_fixture_bound_w": 0.120,  # 120 mW (6.0 V * 20 mA)
        },
    },
    "REG-01": {
        "id": "REG-01",
        "title": "Attainable hold",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "Qualify powered hold from 50% of present open-circuit voltage (0.50 × Voc) up to attainable cell voltage over 1%–100% stated maximum photocurrent with at least 1% current full scale through sink. Lower voltages report NOT_REGULATING. Historical +100 mV full-current point recorded as informational.",
        "parameters": {
            "min_hold_fraction_of_voc": 0.50,  # 50% Voc per Proposal P2 / Spec Rev 2
            "min_hold_voltage_v": 0.100,  # +100 mV retained as informational
            "informational_hold_v": 0.100,
            "min_photocurrent_fraction": 0.01,  # 1%
            "max_photocurrent_fraction": 1.0,  # 100%
            "min_sink_current_fraction": 0.01,  # 1% of IFS
            "below_min_hold_status": "NOT_REGULATING",
        },
    },
    "REG-02": {
        "id": "REG-02",
        "title": "Sweep compliance",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "Verify 0.0 V through voltage full scale at 1%, 10%, 50%, 100% IFS with ≥50 mV reserve between available compliance and voltage needed.",
        "parameters": {
            "min_sweep_command_v": 0.0,
            "legacy_min_sweep_command_v": -0.010,
            "compliance_reserve_min_v": 0.050,
        },
    },
    "REG-03": {
        "id": "REG-03",
        "title": "Cutoff and recovery",
        "section": "5",
        "source": "specification",
        "is_proposal": False,
        "description": "Recover within 10 ms in fast-operation envelope, within 1 s elsewhere in qualified envelope.",
        "parameters": {
            "fast_recovery_max_s": 0.010,
            "qualified_envelope_recovery_max_s": 1.0,
        },
    },
    "ACQ-01": {
        "id": "ACQ-01",
        "title": "Standard fast curve",
        "section": "6",
        "source": "specification",
        "is_proposal": False,
        "description": "Acquire 60 points in ≤100 ms from first DAC update through last conversion, terminating at 0.0 V endpoint.",
        "parameters": {
            "points_count": 60,
            "curve_duration_max_s": 0.100,
            "nominal_point_period_s": 0.100 / 60,
            "final_command_v": 0.0,
        },
    },
    "ACQ-02": {
        "id": "ACQ-02",
        "title": "Sampling schedule",
        "section": "6",
        "source": "specification",
        "is_proposal": False,
        "description": "DAC update at t=0; conversions at 1.2, 1.3, 1.4, 1.5 ms; report arithmetic average of 4 samples.",
        "parameters": {
            "sample_offsets_s": [0.0012, 0.0013, 0.0014, 0.0015],
            "samples_per_point": 4,
        },
    },
    "ACQ-05": {
        "id": "ACQ-05",
        "title": "Campaign and return timing",
        "section": "6",
        "source": "specification",
        "is_proposal": False,
        "description": "≤10 ms to position and settle sweep return, ≤100 ms acquisition, ≤10 ms to restore prior hold. 8 cells complete within 2 s.",
        "parameters": {
            "positioning_settle_max_s": 0.010,
            "acquisition_max_s": 0.100,
            "hold_restore_settle_max_s": 0.010,
            "eight_cell_campaign_max_s": 2.0,
        },
    },
    "ACQ-06": {
        "id": "ACQ-06",
        "title": "Endpoint interpretation",
        "section": "6",
        "source": "specification",
        "is_proposal": False,
        "description": "Report Isc from lowest measured points using short linear extrapolation to 0.0 V and uncertainty. Final point terminal voltage 0.0 to +3.0 mV at stated maximum current.",
        "parameters": {
            "isc_method": "extrapolation",
            "final_terminal_voltage_min_v": 0.0,
            "final_terminal_voltage_max_v": 0.003,
        },
    },
    "ACQ-08": {
        "id": "ACQ-08",
        "title": "Maximum power point tracking (MPPT)",
        "section": "6",
        "source": "specification",
        "is_proposal": False,
        "description": "Active MPPT during hold: 5 mV step (perovskite), 20 mV step (tandem) settling within DYN-02; adaptive update 1.0 s baseline, 100 ms fast mode on >5% current change. Dual-Rate Adaptive P&O or Incremental Conductance.",
        "parameters": {
            "perturbation_step_perovskite_v": 0.005,
            "perturbation_step_tandem_v": 0.020,
            "perturbation_step_v": {
                "perovskite": 0.005,
                "tandem": 0.020,
            },
            "step_settling_rule": "DYN-02",
            "baseline_update_interval_s": 1.0,
            "fast_update_interval_s": 0.100,
            "fast_mode_trigger_current_change_fraction": 0.05,
            "dwell_samples_before_baseline_return": 5,
            "recommended_algorithms": ["dual_rate_adaptive_po", "incremental_conductance"],
            "measurement_delay_after_step_s": 0.005,
        },
    },
    "ENV-02": {
        "id": "ENV-02",
        "title": "Electrical supply",
        "section": "2",
        "source": "specification",
        "is_proposal": False,
        "description": "Provisional normal supply envelope 3.135–3.465 V (nominally 3.3 V) with 20 mV peak-to-peak ripple.",
        "parameters": {
            "supply_nominal_v": 3.3,
            "supply_min_v": 3.135,
            "supply_max_v": 3.465,
            "ripple_peak_to_peak_v": 0.020,
        },
    },
    "ENV-03": {
        "id": "ENV-03",
        "title": "Temperature",
        "section": "2",
        "source": "specification",
        "is_proposal": False,
        "description": "Provisional accuracy envelope -15°C to +65°C; component rating / safe operation -40°C to +85°C.",
        "parameters": {
            "precision_min_c": -15.0,
            "precision_max_c": 65.0,
            "safe_min_c": -40.0,
            "safe_max_c": 85.0,
        },
    },
    "ENV-04": {
        "id": "ENV-04",
        "title": "Harness",
        "section": "2",
        "source": "specification",
        "is_proposal": False,
        "description": "Force loop resistance 0–1.2 Ω (0.60 Ω nominal). Sense path 0–2.0 Ω per lead.",
        "parameters": {
            "force_loop_resistance_nominal_ohm": 0.60,
            "force_loop_resistance_max_ohm": 1.2,
            "sense_lead_resistance_max_ohm": 2.0,
        },
    },
    # Working Assumptions / Revision Proposals
    "P1": {
        "id": "P1",
        "title": "Near-zero sweep endpoint instead of 0 and −10 mV",
        "section": "proposal",
        "source": "proposal_P1",
        "is_proposal": True,
        "description": "Final command is 0 V, actual terminal voltage between 0 and +3 mV at stated maximum current. No negative command required. Electronics range starts at 0 V. −20 mV floor unchanged. Isc by extrapolation.",
        "parameters": {
            "final_command_v": 0.0,
            "terminal_voltage_at_zero_min_v": 0.0,
            "terminal_voltage_at_zero_max_v": 0.003,  # +3 mV
            "no_negative_command_required": True,
            "electronics_range_min_v": 0.0,
            "reverse_voltage_floor_v": -0.020,
            "isc_method": "extrapolation",
            "status": "accepted_formalized_in_specification",
        },
    },
    "P2": {
        "id": "P2",
        "title": "Hold requirement centered on the maximum power point",
        "section": "proposal",
        "source": "proposal_P2",
        "is_proposal": True,
        "description": "Qualify powered hold from 50% of present open-circuit voltage up to attainable voltage at 1–100% photocurrent. Old REG-01 +100 mV point recorded as informational.",
        "parameters": {
            "min_hold_fraction_of_voc": 0.50,
            "min_photocurrent_fraction": 0.01,
            "max_photocurrent_fraction": 1.0,
            "informational_hold_v": 0.100,
            "below_min_hold_status": "NOT_REGULATING",
            "status": "working_assumption_formalized",
        },
    },
    "P3": {
        "id": "P3",
        "title": "Maximum power point tracking (MPPT)",
        "section": "proposal",
        "source": "proposal_P3",
        "is_proposal": True,
        "description": "Held cell perturbation: 5 mV (perovskite), 20 mV (tandem), settling within DYN-02 band. Adaptive update: baseline 1.0 s, fast mode 100 ms on >5% current change. Dual-Rate Adaptive P&O or Incremental Conductance.",
        "parameters": {
            "perturbation_step_perovskite_v": 0.005,  # 5 mV recommended by Package D4
            "perturbation_step_tandem_v": 0.020,      # 20 mV recommended by Package D4
            "perturbation_step_v": {
                "perovskite": 0.005,
                "tandem": 0.020,
            },
            "perturbation_step_max_v": 0.020,         # Maximum across channels
            "step_settling_rule": "DYN-02",
            "baseline_update_interval_s": 1.0,        # 1.0 s recommended by Package D4
            "baseline_update_interval_max_s": 1.0,
            "fast_update_interval_s": 0.100,          # 100 ms recommended by Package D4
            "fast_update_interval_max_s": 0.100,
            "fast_mode_trigger_current_change_fraction": 0.05,  # 5% recommended by Package D4
            "dwell_samples_before_baseline_return": 5,
            "recommended_algorithms": ["dual_rate_adaptive_po", "incremental_conductance"],
            "measurement_delay_after_step_s": 0.005,  # 5 ms (5x DYN-02 margin)
            "status": "recommendations_formalized_in_specification",
        },
    },
    "P5": {
        "id": "P5",
        "title": "Sweep timing as a science parameter",
        "section": "proposal",
        "source": "proposal_P5",
        "is_proposal": True,
        "description": "60 points in 100 ms baseline (~1.67 ms/pt). 40 points alternative (~2.5 ms/pt). Point count, scan rate, and direction configurable.",
        "parameters": {
            "baseline_points_count": 60,
            "baseline_duration_s": 0.100,
            "baseline_point_period_s": 0.100 / 60,
            "relaxed_points_alternative": 40,
            "relaxed_point_period_s": 0.100 / 40,
            "configurable_parameters": ["point_count", "scan_rate", "direction"],
            "status": "working_assumption",
        },
    },
    "P8": {
        "id": "P8",
        "title": "Clarify DYN-01 loop crossover scope and booster stability limits",
        "section": "proposal",
        "source": "proposal_P8",
        "is_proposal": True,
        "description": "Channel servo loop crossover target ≤1 kHz. Compliance booster complete-loop crossover ≤500 kHz, nominal PM ≥60°, corner PM ≥45°, GM ≥10 dB.",
        "parameters": {
            "channel_servo_target_crossover_max_hz": 1000.0,
            "booster_complete_loop_crossover_max_hz": 500000.0,  # ≤500 kHz per Proposal P8
            "booster_nominal_phase_margin_min_deg": 60.0,
            "booster_corner_phase_margin_min_deg": 45.0,
            "booster_gain_margin_min_db": 10.0,
            "status": "clarification_formalized_in_specification",
        },
    },
}

# Alias map for tolerant lookup
_ALIASES: dict[str, str] = {
    "P1": "P1",
    "PROPOSAL_P1": "P1",
    "PROPOSAL-P1": "P1",
    "PROPOSAL_1": "P1",
    "P2": "P2",
    "PROPOSAL_P2": "P2",
    "PROPOSAL-P2": "P2",
    "PROPOSAL_2": "P2",
    "P3": "P3",
    "PROPOSAL_P3": "P3",
    "PROPOSAL-P3": "P3",
    "PROPOSAL_3": "P3",
    "P5": "P5",
    "PROPOSAL_P5": "P5",
    "PROPOSAL-P5": "P5",
    "PROPOSAL_5": "P5",
    "P8": "P8",
    "PROPOSAL_P8": "P8",
    "PROPOSAL-P8": "P8",
    "PROPOSAL_8": "P8",
    "ACQ-08": "ACQ-08",
    "ACQ08": "ACQ-08",
    "MPPT": "ACQ-08",
}


def _normalize_req_id(req_id: str) -> str:
    cleaned = req_id.strip().upper().replace("_", "-")
    if cleaned in _ALIASES:
        return _ALIASES[cleaned]
    cleaned_underscore = req_id.strip().upper().replace("-", "_")
    if cleaned_underscore in _ALIASES:
        return _ALIASES[cleaned_underscore]
    if cleaned in REQUIREMENT_LIMITS:
        return cleaned
    # Handle forms like "acc01" -> "ACC-01"
    for prefix in ("ACC", "DYN", "PWR", "REG", "ACQ", "ENV"):
        if cleaned.startswith(prefix) and not cleaned.startswith(f"{prefix}-"):
            remainder = cleaned[len(prefix):]
            candidate = f"{prefix}-{remainder}"
            if candidate in REQUIREMENT_LIMITS:
                return candidate
    return cleaned


def get_requirement_limit(req_id: str, channel: str | None = None) -> dict[str, Any]:
    """Retrieve requirement record by ID, optionally specializing for a specific channel.

    Args:
        req_id: Requirement identifier (e.g., 'ACC-01', 'DYN-02', 'P1', 'proposal_P1').
        channel: Optional channel profile name ('perovskite', 'tandem', 'silicon').

    Returns:
        A deep copy of the requirement record with parameters specialized for the channel if specified.

    Raises:
        KeyError: If req_id is not found in the registry.
        ValueError: If channel is provided but not in CHANNELS.
    """
    canonical_id = _normalize_req_id(req_id)
    if canonical_id not in REQUIREMENT_LIMITS:
        available = sorted(REQUIREMENT_LIMITS.keys())
        raise KeyError(f"Unknown requirement ID: {req_id!r}. Available requirements: {available}")

    record = copy.deepcopy(REQUIREMENT_LIMITS[canonical_id])

    if channel is not None:
        channel_key = channel.strip().lower()
        if channel_key not in CHANNELS:
            raise ValueError(f"Unknown channel profile: {channel!r}. Available channels: {sorted(CHANNELS.keys())}")

        channel_info = CHANNELS[channel_key]
        record["channel"] = channel_key

        # Specialize parameters if channel-specific data exists
        if canonical_id == "ACC-02":
            per_channel = record["parameters"].get("per_channel", {}).get(channel_key, {})
            record["channel_parameters"] = per_channel
            record["parameters"]["current_full_scale_a"] = per_channel.get("current_full_scale_a")
            record["parameters"]["absolute_allowance_a"] = per_channel.get("absolute_allowance_a")
            record["parameters"]["scaled_absolute_allowance_a"] = per_channel.get("scaled_absolute_allowance_a")
        elif canonical_id == "DYN-02":
            band = record["parameters"].get("per_channel_current_band_a", {}).get(channel_key)
            record["channel_parameters"] = {
                "current_band_a": band,
                "terminal_voltage_band_v": record["parameters"]["terminal_voltage_band_v"],
                "settling_time_limit_s": record["parameters"]["settling_time_limit_s"],
            }
        elif canonical_id in ("P1", "P2"):
            record["channel_parameters"] = {
                "channel": channel_key,
                "stated_max_current_a": channel_info["stated_max_current_a"],
                "stated_max_voltage_v": channel_info["stated_max_voltage_v"],
            }
        elif canonical_id in ("P3", "ACQ-08"):
            step = 0.020 if channel_key == "tandem" else 0.005
            record["channel_parameters"] = {
                "channel": channel_key,
                "perturbation_step_v": step,
                "baseline_update_interval_s": 1.0,
                "fast_update_interval_s": 0.100,
            }
            record["parameters"]["perturbation_step_v"] = step
        elif canonical_id == "DYN-04":
            max_v = channel_info["stated_max_voltage_v"]
            frac = record["parameters"].get("settled_relative_fraction", 0.0005)
            limit_v = max(record["parameters"]["settled_disturbance_v"], frac * max_v)
            mpp_v = 4.471 if channel_key == "tandem" else (1.054 if channel_key == "perovskite" else 1.60)
            record["channel_parameters"] = {
                "channel": channel_key,
                "peak_disturbance_v": record["parameters"]["peak_disturbance_v"],
                "settled_disturbance_v": limit_v,
                "settled_disturbance_at_mpp_v": max(record["parameters"]["settled_disturbance_v"], frac * mpp_v),
                "settling_time_s": record["parameters"]["settling_time_s"],
            }

    return record


def build_experiment_limits(
    channel_profile: str,
    *,
    include_proposal_limits: bool = True,
    use_scaled_margin: bool = True,
    full_scale_basis: str = "channels_json",
    terminal_min_v: float | None = None,
    terminal_max_v: float | None = None,
    include_settling: bool = False,
    include_raw: bool = False,
    include_isc: bool = False,
    include_pmax: bool = False,
) -> dict[str, Any]:
    """Construct a standard experiment limits block conforming to the screening contract schema.

    Args:
        channel_profile: Target channel profile name ('perovskite', 'tandem', 'silicon').
        include_proposal_limits: If True, uses working assumptions (proposals P1/P2) for default
            ranges (e.g., terminal_min_v defaults to 0.0 V instead of -0.010 V).
        use_scaled_margin: If True (default for screening), applies ACC-07 75% scaling.
        full_scale_basis: Basis for current full scale. 'channels_json' (default) uses configured
            IPH (3.0 mA perovskite, 17.0 mA tandem); 'electronics_range' uses Table 2.1 compliance
            ranges (3.5 mA perovskite, 20.0 mA tandem).
        terminal_min_v: Optional explicit minimum terminal voltage bound.
        terminal_max_v: Optional explicit maximum terminal voltage bound.
        include_settling: If True, includes DYN-02 settling_band_v (0.5 mV) and settling_limit_s (1 ms).
        include_raw: If True, includes raw_voltage_readout_v and raw_current_readout_a blocks.
        include_isc: If True, includes an isc_a allowance block.
        include_pmax: If True, includes a sampled_pmax_w allowance block.

    Returns:
        A dictionary of limits valid under the screening contract schema.
    """
    channel_key = channel_profile.strip().lower()
    if channel_key not in CHANNELS:
        raise ValueError(f"Unknown channel profile: {channel_profile!r}. Available channels: {sorted(CHANNELS.keys())}")

    channel_info = CHANNELS[channel_key]
    scale = ACC_07_SCALING if use_scaled_margin else 1.0

    # Current full scale selection
    if full_scale_basis == "electronics_range":
        i_fs = channel_info["electronics_current_max_a"]
    elif full_scale_basis in ("channels_json", "stated_max"):
        i_fs = channel_info["current_full_scale_a"]
    else:
        raise ValueError(
            f"Unknown full_scale_basis: {full_scale_basis!r}. Use 'channels_json', 'stated_max', or 'electronics_range'."
        )

    # 1. Voltage readout error (ACC-01)
    acc01 = REQUIREMENT_LIMITS["ACC-01"]["parameters"]
    voltage_readout = {
        "absolute": round(acc01["absolute_allowance_v"] * scale, 9),
        "relative": round(acc01["relative_allowance"] * scale, 9),
    }

    # 2. Current readout error (ACC-02)
    acc02 = REQUIREMENT_LIMITS["ACC-02"]["parameters"]
    current_readout = {
        "absolute": round(acc02["absolute_fraction_of_full_scale"] * i_fs * scale, 12),
        "relative": round(acc02["relative_allowance"] * scale, 9),
    }

    # 3. Command error (ACC-03)
    acc03 = REQUIREMENT_LIMITS["ACC-03"]["parameters"]
    command_v = {
        "absolute": round(acc03["absolute_allowance_v"] * scale, 9),
        "relative": round(acc03["relative_allowance"] * scale, 9),
    }

    out: dict[str, Any] = {
        "voltage_readout_v": voltage_readout,
        "current_readout_a": current_readout,
        "command_v": command_v,
    }

    # Optional raw readouts
    if include_raw:
        out["raw_voltage_readout_v"] = copy.deepcopy(voltage_readout)
        out["raw_current_readout_a"] = copy.deepcopy(current_readout)

    # Terminal bounds
    if terminal_min_v is not None:
        out["terminal_min_v"] = terminal_min_v
    elif include_proposal_limits:
        # Proposal P1: ranges start at 0 V
        out["terminal_min_v"] = REQUIREMENT_LIMITS["P1"]["parameters"]["electronics_range_min_v"]
    else:
        # Legacy Table 2.1 pre-proposal baseline: ranges started at -10 mV
        out["terminal_min_v"] = channel_info.get(
            "legacy_electronics_voltage_min_v", channel_info["electronics_voltage_min_v"]
        )

    if terminal_max_v is not None:
        out["terminal_max_v"] = terminal_max_v

    # Settling check (DYN-02)
    if include_settling:
        dyn02 = REQUIREMENT_LIMITS["DYN-02"]["parameters"]
        out["settling_band_v"] = dyn02["terminal_voltage_band_v"]
        out["settling_limit_s"] = dyn02["settling_time_limit_s"]

    # Optional Isc check
    if include_isc:
        out["isc_a"] = {
            "absolute": round(acc02["absolute_fraction_of_full_scale"] * i_fs * scale, 12),
            "relative": round(acc02["relative_allowance"] * scale, 9),
        }

    # Optional Pmax check
    if include_pmax:
        # Pmax = V * I; combined relative allowance ~ 0.5% (scaled 0.375%)
        out["sampled_pmax_w"] = {
            "absolute": 1e-6,
            "relative": round(0.005 * scale, 9),
        }

    return out


def get_dyn04_limit_v(v_term: float) -> float:
    """Evaluate authoritative DYN-04 settled disturbance voltage limit for a given terminal voltage.

    Standard definition: max(1.0 mV, 0.05% * V_term)
    - For low-voltage channels (e.g. Perovskite V_term <= 1.20 V, Silicon V_term <= 1.90 V),
      0.05% * V_term <= 0.95 mV < 1.0 mV, yielding the absolute 1.0 mV limit.
    - For high-voltage channels (e.g. Tandem holding at MPP 4.471 V),
      0.05% * 4.471 V = 2.2355 mV (~2.24 mV), providing margin proportional to the dynamic range.

    Args:
        v_term: Victim channel terminal voltage in Volts.

    Returns:
        Allowable settled disturbance magnitude limit in Volts.
    """
    return max(0.001, 0.0005 * abs(float(v_term)))
