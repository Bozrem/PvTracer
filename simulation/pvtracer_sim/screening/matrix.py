"""Standard 12-case screening matrix runner and cross-circuit comparison reporting.

Implements the authoritative 12-case screening matrix from docs/iteration-plan-2026-10-25.md:
  1. Hold near maximum power point at 1%, 10%, 50%, 100% light (photocurrent) with single-diode source.
  2. REG-01 point (+100 mV at full current), marked informational.
  3. Sweep endpoint: 0 V command at stated max current, scored against [0, +3 mV] within per-point time.
  4. Full 60-point fast curve within 100 ms with ACQ-02 sampling schedule ([1.2, 1.3, 1.4, 1.5] ms).
  5. Adjacent step settling (21 mV perovskite, 90 mV tandem) against 1 ms DYN-02 settling.
  6. Large positioning steps scored against 10 ms positioning budget (ACQ-05).
  7. Source capacitance sweep: 0, 10 nF, 100 nF, 1 µF (plus 10 µF informational).
  8. Supply voltage envelope: 3.135 V, 3.3 V, 3.465 V (ENV-02).
  9. Temperature envelope: -15 °C, +25 °C, +65 °C (ENV-03).
  10. Harness resistance: 0 Ω, 0.6 Ω, 1.2 Ω (ENV-04).
  11. One-at-a-time component tolerance variations on compensation/feedback parts.
  12. SIM-06 timestep and tolerance verification on worst-case condition.

Generates structured comparison reports:
  - matrix_comparison.json
  - matrix_comparison.md
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from typing import Any, Mapping

from .contracts import normalize_experiment
from .engine import DEFAULT_SIMULATION_ROOT, run_experiment
from .limits import CHANNELS, build_experiment_limits
from .source import single_diode_mpp


def _stated_cell_parameters(profile: str) -> dict[str, Any]:
    """Retrieve stated physical cell parameters for single-diode source definition."""
    p = profile.lower().strip()
    if p == "perovskite":
        return {
            "iph_a": 0.003,
            "is_a": 1.0e-14,
            "n": 1.757,
            "rs_ohm": 0.5,
            "rsh_ohm": 100000.0,
            "capacitance_f": 0.0,
            "stated_max_voltage_v": 1.20,
            "step_v": 0.021,  # 21 mV adjacent step
        }
    elif p == "tandem":
        return {
            "iph_a": 0.017,
            "is_a": 1.0e-11,
            "n": 9.466,
            "rs_ohm": 0.5,
            "rsh_ohm": 200000.0,
            "capacitance_f": 0.0,
            "stated_max_voltage_v": 5.20,
            "step_v": 0.088,  # ~90 mV adjacent step
        }
    raise ValueError(f"unsupported profile for screening matrix: {profile!r}. Available: ['perovskite', 'tandem']")


def _candidate_default_parameters(channel_circuit: str, profile: str) -> dict[str, float]:
    """Retrieve candidate-specific parameters for known candidates (e.g. channel_rsource.cir)."""
    p = profile.lower().strip()
    c = str(channel_circuit).lower()
    if "rsource" in c:
        r_source = 30.0 if p == "perovskite" else 5.1
        return {
            "R_SOURCE": r_source,
            "C_PLUS": 4.7e-08,
            "RMEAS_IN": 100000.0,
            "RINT": 100000.0,
            "CINT": 4.7e-08,
            "RGATE": 100.0,
        }
    return {}


def build_screening_matrix(
    profile: str = "perovskite",
    channel_circuit: str = "circuits/channel.cir",
) -> list[dict[str, Any]]:
    """Build the standard 12-item screening matrix for the specified profile and circuit.

    Returns a list of 12 matrix item descriptors, each containing one or more
    valid screening experiment definitions.
    """
    p = profile.lower().strip()
    cell = _stated_cell_parameters(p)
    adapter = f"pvtracer-{p}"
    v_max = cell["stated_max_voltage_v"]
    iph_full = cell["iph_a"]
    limits_base = build_experiment_limits(p, use_scaled_margin=True)
    cand_params = _candidate_default_parameters(channel_circuit, p)

    items: list[dict[str, Any]] = []

    # -------------------------------------------------------------------------
    # Item 1: MPP hold at 1%, 10%, 50%, 100% light with single-diode source
    # -------------------------------------------------------------------------
    light_levels = [
        ("100pct", 1.00),
        ("50pct", 0.50),
        ("10pct", 0.10),
        ("01pct", 0.01),
    ]
    item1_experiments = []
    for suffix, fraction in light_levels:
        iph = iph_full * fraction
        src = {
            "kind": "single_diode",
            "iph_a": iph,
            "is_a": cell["is_a"],
            "n": cell["n"],
            "rs_ohm": cell["rs_ohm"],
            "rsh_ohm": cell["rsh_ohm"],
            "capacitance_f": 0.0,
        }
        mpp = single_diode_mpp(src)
        vmpp = round(mpp["vmpp_v"], 5)
        exp = {
            "schema_version": 1,
            "id": f"matrix_01_mpp_hold_{suffix}",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": f"Item 1: MPP hold at {int(fraction*100)}% illumination (Vmpp={vmpp:.4f} V, single-diode source)",
            "source": src,
            "protocol": {
                "initial_voltage_v": vmpp,
                "commands_v": [vmpp],
                "precondition_s": 0.002,
                "point_period_s": 0.003,
                "transition_s": 0.0001,
                "sample_offsets_s": [0.0],
            },
            "conditions": [{
                "id": f"light_{suffix}",
                "temperature_c": 25.0,
                "supply_v": 3.3,
                "settle_s": 0.001,
                "max_timestep_s": 0.00001,
                "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1},
            }],
            "limits": dict(limits_base),
        }
        item1_experiments.append(exp)

    items.append({
        "matrix_item": 1,
        "id": "matrix_01_mpp_hold",
        "title": "MPP Hold (1%, 10%, 50%, 100% Light)",
        "description": "Holds near the analytic maximum power point across 4 illumination levels using a physical single-diode source.",
        "informational": False,
        "experiments": item1_experiments,
    })

    # -------------------------------------------------------------------------
    # Item 2: REG-01 hold (+100 mV at full current), informational
    # -------------------------------------------------------------------------
    v_reg01 = 0.100
    src_reg01 = {
        "kind": "single_diode",
        "iph_a": iph_full,
        "is_a": cell["is_a"],
        "n": cell["n"],
        "rs_ohm": cell["rs_ohm"],
        "rsh_ohm": cell["rsh_ohm"],
        "capacitance_f": 0.0,
    }
    items.append({
        "matrix_item": 2,
        "id": "matrix_02_reg01_hold",
        "title": "REG-01 Hold (+100 mV at Full Current)",
        "description": "Legacy REG-01 hold condition (+100 mV command at full stated current); marked informational.",
        "informational": True,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_02_reg01_hold",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": "Item 2: REG-01 +100 mV hold at full cell current (informational)",
            "source": src_reg01,
            "protocol": {
                "initial_voltage_v": v_reg01,
                "commands_v": [v_reg01],
                "precondition_s": 0.002,
                "point_period_s": 0.003,
                "transition_s": 0.0001,
                "sample_offsets_s": [0.0],
            },
            "conditions": [{
                "id": "nominal",
                "temperature_c": 25.0,
                "supply_v": 3.3,
                "settle_s": 0.001,
                "max_timestep_s": 0.00001,
                "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1},
            }],
            "limits": dict(limits_base),
        }],
    })

    # -------------------------------------------------------------------------
    # Item 3: Sweep endpoint: 0 V command at stated max current, scored against [0, +3 mV]
    # -------------------------------------------------------------------------
    limits_ep = build_experiment_limits(p, use_scaled_margin=True, terminal_min_v=0.0, terminal_max_v=0.003)
    items.append({
        "matrix_item": 3,
        "id": "matrix_03_sweep_endpoint",
        "title": "Sweep Endpoint (0 V Command at Full Current)",
        "description": "0 V sweep command endpoint at stated maximum current, scored strictly against [0, +3 mV] terminal voltage.",
        "informational": False,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_03_sweep_endpoint",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": "Item 3: 0 V command endpoint scored against [0, +3 mV] per Proposal P1",
            "source": src_reg01,
            "protocol": {
                "initial_voltage_v": 0.050,
                "commands_v": [0.050, 0.000],
                "precondition_s": 0.002,
                "point_period_s": 0.0025,
                "transition_s": 0.00001,
                "sample_offsets_s": [0.0],
            },
            "conditions": [{
                "id": "endpoint",
                "temperature_c": 25.0,
                "supply_v": 3.3,
                "settle_s": 0.0015,
                "max_timestep_s": 0.00001,
                "parameters": {"SWEEP_EN": 1, "INITIALIZE_OP": 1},
            }],
            "limits": limits_ep,
        }],
    })

    # -------------------------------------------------------------------------
    # Item 4: Full 60-point fast curve in 100 ms with ACQ-02 sampling schedule
    # -------------------------------------------------------------------------
    n_points = 60
    v_top = round(v_max * 0.96, 4)
    curve_commands = [round(v_top * (n_points - 1 - i) / (n_points - 1), 6) for i in range(n_points)]
    point_period = 0.100 / n_points  # ~1.6667 ms
    items.append({
        "matrix_item": 4,
        "id": "matrix_04_fast_curve_60pt",
        "title": "Full 60-Point Fast Curve (100 ms, ACQ-02)",
        "description": "Complete 60-point sweep executed in 100 ms with ACQ-02 four-acquisition schedule ([1.2, 1.3, 1.4, 1.5] ms).",
        "informational": False,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_04_fast_curve_60pt",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": "Item 4: 60-point IV curve in 100 ms with ACQ-02 sample offsets",
            "source": src_reg01,
            "protocol": {
                "initial_voltage_v": curve_commands[0],
                "commands_v": curve_commands,
                "precondition_s": 0.005,
                "point_period_s": point_period,
                "transition_s": 0.00001,
                "sample_offsets_s": [0.0, 0.0001, 0.0002, 0.0003],
            },
            "conditions": [{
                "id": "fast_sweep",
                "temperature_c": 25.0,
                "supply_v": 3.3,
                "settle_s": 0.0012,  # samples at 1.2, 1.3, 1.4, 1.5 ms
                "max_timestep_s": 0.00001,
                "parameters": {"SWEEP_EN": 1, "INITIALIZE_OP": 1},
            }],
            "limits": dict(limits_base),
        }],
    })

    # -------------------------------------------------------------------------
    # Item 5: Adjacent step settling (21 mV perovskite, 90 mV tandem) against 1 ms DYN-02
    # -------------------------------------------------------------------------
    v_step_init = round(v_max * 0.35, 3)
    v_step_final = round(v_step_init - cell["step_v"], 3)
    limits_dyn02 = build_experiment_limits(p, use_scaled_margin=True, include_settling=True)
    items.append({
        "matrix_item": 5,
        "id": "matrix_05_adjacent_step_dyn02",
        "title": "Adjacent Step Settling (DYN-02 1 ms Limit)",
        "description": f"Adjacent curve step ({cell['step_v']*1000:.0f} mV) with 5 µs DAC transition, scored against 1 ms DYN-02 settling (±0.5 mV).",
        "informational": False,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_05_adjacent_step_dyn02",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": f"Item 5: {cell['step_v']*1000:.0f} mV step response against 1 ms DYN-02 settling",
            "source": src_reg01,
            "protocol": {
                "initial_voltage_v": v_step_init,
                "commands_v": [v_step_init, v_step_final],
                "precondition_s": 0.005,
                "point_period_s": 0.003,
                "transition_s": 0.000005,
                "sample_offsets_s": [0.0, 0.0001, 0.0002, 0.0003],
            },
            "conditions": [{
                "id": "adjacent_step",
                "temperature_c": 25.0,
                "supply_v": 3.3,
                "settle_s": 0.0012,
                "max_timestep_s": 0.000005,
                "parameters": {"SWEEP_EN": 1, "INITIALIZE_OP": 1},
            }],
            "limits": limits_dyn02,
        }],
    })

    # -------------------------------------------------------------------------
    # Item 6: Large positioning steps scored against 10 ms positioning budget (ACQ-05)
    # -------------------------------------------------------------------------
    v_pos_init = 0.100
    v_pos_final = round(v_max * 0.70, 3)
    limits_acq05 = build_experiment_limits(p, use_scaled_margin=True, include_settling=True)
    limits_acq05["settling_limit_s"] = 0.010  # 10 ms budget per ACQ-05
    items.append({
        "matrix_item": 6,
        "id": "matrix_06_large_positioning_acq05",
        "title": "Large Positioning Step (ACQ-05 10 ms Budget)",
        "description": f"Large positioning step ({v_pos_init:g} V -> {v_pos_final:g} V) scored against ACQ-05 10 ms positioning budget.",
        "informational": False,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_06_large_positioning_acq05",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": "Item 6: Large positioning step against 10 ms settling budget",
            "source": src_reg01,
            "protocol": {
                "initial_voltage_v": v_pos_init,
                "commands_v": [v_pos_init, v_pos_final],
                "precondition_s": 0.005,
                "point_period_s": 0.015,
                "transition_s": 0.00001,
                "sample_offsets_s": [0.001],
            },
            "conditions": [{
                "id": "large_step",
                "temperature_c": 25.0,
                "supply_v": 3.3,
                "settle_s": 0.010,
                "max_timestep_s": 0.00001,
                "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1},
            }],
            "limits": limits_acq05,
        }],
    })

    # -------------------------------------------------------------------------
    # Item 7: Source capacitance sweep: 0, 10 nF, 100 nF, 1 µF (plus 10 µF informational)
    # -------------------------------------------------------------------------
    caps = [
        ("0nf", 0.0, False),
        ("10nf", 10.0e-9, False),
        ("100nf", 100.0e-9, False),
        ("1uf", 1.0e-6, False),
        ("10uf", 10.0e-6, True),
    ]
    item7_experiments = []
    for suffix, cap_val, is_info in caps:
        src_c = dict(src_reg01, capacitance_f=cap_val)
        exp = {
            "schema_version": 1,
            "id": f"matrix_07_cap_{suffix}",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": f"Item 7: Source capacitance C={cap_val:g} F {'(informational)' if is_info else ''}",
            "source": src_c,
            "protocol": {
                "initial_voltage_v": 0.400,
                "commands_v": [0.400, 0.350],
                "precondition_s": 0.003,
                "point_period_s": 0.003,
                "transition_s": 0.0001,
                "sample_offsets_s": [0.001],
            },
            "conditions": [{
                "id": f"cap_{suffix}",
                "temperature_c": 25.0,
                "supply_v": 3.3,
                "settle_s": 0.001,
                "max_timestep_s": 0.00001,
                "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1},
            }],
            "limits": dict(limits_base),
        }
        item7_experiments.append(exp)

    items.append({
        "matrix_item": 7,
        "id": "matrix_07_capacitance_sweep",
        "title": "Source Capacitance Sweep (0, 10 nF, 100 nF, 1 µF, 10 µF)",
        "description": "Evaluates stability and terminal voltage tracking across 5 source capacitance decades (10 µF marked informational).",
        "informational": False,
        "experiments": item7_experiments,
    })

    # -------------------------------------------------------------------------
    # Item 8: Supply voltage envelope: 3.135 V, 3.3 V, 3.465 V (ENV-02)
    # -------------------------------------------------------------------------
    items.append({
        "matrix_item": 8,
        "id": "matrix_08_supply_envelope",
        "title": "Supply Voltage Envelope (3.135 V, 3.3 V, 3.465 V)",
        "description": "ENV-02 operating supply voltage envelope: nominal 3.3 V ±4.1% (3.135 V min, 3.465 V max).",
        "informational": False,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_08_supply_envelope",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": "Item 8: Supply voltage variation across ENV-02 limits",
            "source": src_reg01,
            "protocol": {
                "initial_voltage_v": 0.400,
                "commands_v": [0.400],
                "precondition_s": 0.002,
                "point_period_s": 0.003,
                "transition_s": 0.0001,
                "sample_offsets_s": [0.001],
            },
            "conditions": [
                {"id": "supply_3v135", "temperature_c": 25.0, "supply_v": 3.135, "settle_s": 0.001, "max_timestep_s": 0.00001, "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1}},
                {"id": "supply_3v300", "temperature_c": 25.0, "supply_v": 3.300, "settle_s": 0.001, "max_timestep_s": 0.00001, "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1}},
                {"id": "supply_3v465", "temperature_c": 25.0, "supply_v": 3.465, "settle_s": 0.001, "max_timestep_s": 0.00001, "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1}},
            ],
            "limits": dict(limits_base),
        }],
    })

    # -------------------------------------------------------------------------
    # Item 9: Temperature envelope: -15 °C, +25 °C, +65 °C (ENV-03)
    # -------------------------------------------------------------------------
    items.append({
        "matrix_item": 9,
        "id": "matrix_09_temperature_envelope",
        "title": "Temperature Envelope (-15 °C, +25 °C, +65 °C)",
        "description": "ENV-03 operating temperature envelope across cold (-15 °C), room (+25 °C), and hot (+65 °C).",
        "informational": False,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_09_temperature_envelope",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": "Item 9: Temperature variation across ENV-03 limits",
            "source": src_reg01,
            "protocol": {
                "initial_voltage_v": 0.400,
                "commands_v": [0.400],
                "precondition_s": 0.002,
                "point_period_s": 0.003,
                "transition_s": 0.0001,
                "sample_offsets_s": [0.001],
            },
            "conditions": [
                {"id": "temp_m15c", "temperature_c": -15.0, "supply_v": 3.3, "settle_s": 0.001, "max_timestep_s": 0.00001, "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1}},
                {"id": "temp_p25c", "temperature_c": 25.0, "supply_v": 3.3, "settle_s": 0.001, "max_timestep_s": 0.00001, "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1}},
                {"id": "temp_p65c", "temperature_c": 65.0, "supply_v": 3.3, "settle_s": 0.001, "max_timestep_s": 0.00001, "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1}},
            ],
            "limits": dict(limits_base),
        }],
    })

    # -------------------------------------------------------------------------
    # Item 10: Harness resistance: 0 Ω, 0.6 Ω, 1.2 Ω (ENV-04)
    # -------------------------------------------------------------------------
    items.append({
        "matrix_item": 10,
        "id": "matrix_10_harness_resistance",
        "title": "Harness Resistance (0 Ω, 0.6 Ω, 1.2 Ω)",
        "description": "ENV-04 harness Kelvin lead resistance sweep: ideal 0 Ω, nominal 0.6 Ω loop, and maximum 1.2 Ω loop.",
        "informational": False,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_10_harness_resistance",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": "Item 10: Harness Kelvin loop resistance variation",
            "source": src_reg01,
            "protocol": {
                "initial_voltage_v": 0.400,
                "commands_v": [0.400],
                "precondition_s": 0.002,
                "point_period_s": 0.003,
                "transition_s": 0.0001,
                "sample_offsets_s": [0.001],
            },
            "conditions": [
                {"id": "harness_0r0", "temperature_c": 25.0, "supply_v": 3.3, "settle_s": 0.001, "max_timestep_s": 0.00001,
                 "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1, "R_FORCE_LEAD": 0.0, "R_SENSE_LEAD": 0.0, "R_CONN": 0.0, "R_SENSE_CONN": 0.0}},
                {"id": "harness_0r6", "temperature_c": 25.0, "supply_v": 3.3, "settle_s": 0.001, "max_timestep_s": 0.00001,
                 "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1, "R_FORCE_LEAD": 0.3, "R_SENSE_LEAD": 0.3, "R_CONN": 0.0, "R_SENSE_CONN": 0.0}},
                {"id": "harness_1r2", "temperature_c": 25.0, "supply_v": 3.3, "settle_s": 0.001, "max_timestep_s": 0.00001,
                 "parameters": {"SWEEP_EN": 0, "INITIALIZE_OP": 1, "R_FORCE_LEAD": 0.6, "R_SENSE_LEAD": 0.6, "R_CONN": 0.0, "R_SENSE_CONN": 0.0}},
            ],
            "limits": dict(limits_base),
        }],
    })

    # -------------------------------------------------------------------------
    # Item 11: One-at-a-time tolerance on compensation and feedback parts
    # -------------------------------------------------------------------------
    sim_root = Path(DEFAULT_SIMULATION_ROOT)
    channels_cfg = json.loads((sim_root / "config/channels.json").read_text())["profiles"][p]["parameters"]
    rfb_nom = channels_cfg["RFB"]
    rdiff_nom = channels_cfg["RDIFF_IN"]
    rshunt_nom = channels_cfg["RSHUNT"]
    cint_nom = cand_params.get("CINT", channels_cfg["CINT"])
    rint_nom = cand_params.get("RINT", channels_cfg["RINT"])
    cdiff_nom = channels_cfg["CDIFF"]

    tol_conditions = [
        {"id": "rfb_plus_1pct", "parameters": {"RFB": rfb_nom * 1.01}},
        {"id": "rfb_minus_1pct", "parameters": {"RFB": rfb_nom * 0.99}},
        {"id": "rdiff_plus_1pct", "parameters": {"RDIFF_IN": rdiff_nom * 1.01}},
        {"id": "rdiff_minus_1pct", "parameters": {"RDIFF_IN": rdiff_nom * 0.99}},
        {"id": "rshunt_plus_1pct", "parameters": {"RSHUNT": rshunt_nom * 1.01}},
        {"id": "rshunt_minus_1pct", "parameters": {"RSHUNT": rshunt_nom * 0.99}},
        {"id": "cint_plus_10pct", "parameters": {"CINT": cint_nom * 1.10}},
        {"id": "cint_minus_10pct", "parameters": {"CINT": cint_nom * 0.90}},
        {"id": "rint_plus_5pct", "parameters": {"RINT": rint_nom * 1.05}},
        {"id": "rint_minus_5pct", "parameters": {"RINT": rint_nom * 0.95}},
        {"id": "cdiff_plus_10pct", "parameters": {"CDIFF": cdiff_nom * 1.10}},
        {"id": "cdiff_minus_10pct", "parameters": {"CDIFF": cdiff_nom * 0.90}},
    ]
    for c in tol_conditions:
        c.update({
            "temperature_c": 25.0,
            "supply_v": 3.3,
            "settle_s": 0.001,
            "max_timestep_s": 0.00001,
        })
        c["parameters"].update({"SWEEP_EN": 0, "INITIALIZE_OP": 1})

    items.append({
        "matrix_item": 11,
        "id": "matrix_11_component_tolerances",
        "title": "One-At-A-Time Component Tolerances",
        "description": "One-at-a-time tolerance sweeps on feedback resistors (±1%), shunt (±1%), integrator C/R (±10%/±5%), and input diff filter (±10%).",
        "informational": False,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_11_component_tolerances",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": "Item 11: One-at-a-time component tolerance variations on feedback and compensation",
            "source": src_reg01,
            "protocol": {
                "initial_voltage_v": 0.400,
                "commands_v": [0.400],
                "precondition_s": 0.002,
                "point_period_s": 0.003,
                "transition_s": 0.0001,
                "sample_offsets_s": [0.001],
            },
            "conditions": tol_conditions,
            "limits": dict(limits_base),
        }],
    })

    # -------------------------------------------------------------------------
    # Item 12: SIM-06 on the worst case
    # -------------------------------------------------------------------------
    src_sim06 = dict(src_reg01, capacitance_f=100.0e-9)
    items.append({
        "matrix_item": 12,
        "id": "matrix_12_sim06_worst_case",
        "title": "SIM-06 Worst-Case Simulator Verification",
        "description": "Multi-stress worst case (hot 65 °C + low 3.135 V supply + 1.2 Ω harness + 100 nF capacitance) with halved simulator timestep.",
        "informational": False,
        "experiments": [{
            "schema_version": 1,
            "id": "matrix_12_sim06_worst_case",
            "adapter": adapter,
            "channel_circuit": channel_circuit,
            "description": "Item 12: SIM-06 convergence verification on worst-case stress condition",
            "source": src_sim06,
            "protocol": {
                "initial_voltage_v": 0.400,
                "commands_v": [0.400],
                "precondition_s": 0.002,
                "point_period_s": 0.003,
                "transition_s": 0.0001,
                "sample_offsets_s": [0.001],
            },
            "conditions": [{
                "id": "sim06_worst_stress",
                "temperature_c": 65.0,
                "supply_v": 3.135,
                "settle_s": 0.001,
                "max_timestep_s": 0.000001,  # 1 µs tightened timestep per SIM-06
                "parameters": {
                    "SWEEP_EN": 0,
                    "INITIALIZE_OP": 1,
                    "R_FORCE_LEAD": 0.6,
                    "R_SENSE_LEAD": 0.6,
                    "R_CONN": 0.0,
                    "R_SENSE_CONN": 0.0,
                },
            }],
            "limits": dict(limits_base),
        }],
    })

    if cand_params:
        for it in items:
            for exp in it["experiments"]:
                if "adapter_parameters" not in exp:
                    exp["adapter_parameters"] = dict(cand_params)
                else:
                    exp["adapter_parameters"] = dict(cand_params) | exp["adapter_parameters"]

    return items


def _execute_experiment_list(
    experiments: list[dict[str, Any]],
    output_root: Path,
    executable: str | None = None,
    timeout_s: float | None = None,
    max_workers: int = 1,
) -> dict[str, dict[str, Any]]:
    """Execute a list of screening experiments and map results by condition ID."""
    results_by_exp: dict[str, dict[str, Any]] = {}

    def _run_single(exp: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        exp_id = exp["id"]
        exp_dir = output_root / exp_id
        res = run_experiment(exp, output_root=exp_dir, executable=executable, timeout_s=timeout_s)
        return exp_id, res

    if max_workers > 1 and len(experiments) > 1:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for exp_id, res in pool.map(_run_single, experiments):
                results_by_exp[exp_id] = res
    else:
        for exp in experiments:
            exp_id, res = _run_single(exp)
            results_by_exp[exp_id] = res

    return results_by_exp


def _extract_condition_summary(cond_res: dict[str, Any]) -> dict[str, Any]:
    """Extract metrics, margins, and status from a condition screening result."""
    status = cond_res.get("status", "INVALID")
    screening = cond_res.get("screening_result", {})
    metrics = screening.get("metrics", [])
    reasons = screening.get("reasons", [])

    margins = [m["margin"] for m in metrics if m.get("margin") is not None and math.isfinite(m["margin"])]
    min_margin = min(margins) if margins else None

    # Key metric extracts
    v_margin = next((m["margin"] for m in metrics if m.get("id") == "voltage_readout_v"), None)
    i_margin = next((m["margin"] for m in metrics if m.get("id") == "current_readout_a"), None)
    cmd_margin = next((m["margin"] for m in metrics if m.get("id") == "command_v"), None)
    settling_val = next((m["value"] for m in metrics if m.get("id") == "settling_limit_s"), None)

    return {
        "status": status,
        "min_margin": min_margin,
        "voltage_margin": v_margin,
        "current_margin": i_margin,
        "command_margin": cmd_margin,
        "settling_time_s": settling_val,
        "reasons": reasons,
    }


def run_screening_matrix(
    profile: str = "perovskite",
    candidate_circuit: str | None = None,
    output_dir: Path | str | None = None,
    executable: str | None = None,
    timeout_s: float | None = None,
    jobs: int = 1,
    simulation_root: Path | str | None = None,
    selected_items: list[int] | None = None,
) -> dict[str, Any]:
    """Execute the 12-case screening matrix and generate comparison JSON and Markdown."""
    sim_root = Path(simulation_root or DEFAULT_SIMULATION_ROOT).resolve()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    if output_dir is not None:
        out_root = Path(output_dir).resolve()
    else:
        out_root = sim_root / "runs" / "screening" / f"matrix_{timestamp}_{profile}"
    out_root.mkdir(parents=True, exist_ok=True)

    # Build matrix items for baseline
    baseline_circuit = "circuits/channel.cir"
    baseline_items = build_screening_matrix(profile, channel_circuit=baseline_circuit)

    # Filter items if requested
    if selected_items is not None:
        sel_set = set(selected_items)
        baseline_items = [it for it in baseline_items if it["matrix_item"] in sel_set]

    # Collect all baseline experiments
    baseline_experiments = [exp for it in baseline_items for exp in it["experiments"]]

    # Run baseline experiments
    baseline_run_dir = out_root / "baseline"
    baseline_run_dir.mkdir(exist_ok=True)
    baseline_results = _execute_experiment_list(
        baseline_experiments,
        baseline_run_dir,
        executable=executable,
        timeout_s=timeout_s,
        max_workers=jobs,
    )

    # If candidate circuit provided, build and run candidate experiments
    candidate_results: dict[str, dict[str, Any]] | None = None
    if candidate_circuit is not None:
        cand_run_dir = out_root / "candidate"
        cand_run_dir.mkdir(exist_ok=True)
        candidate_items = build_screening_matrix(profile, channel_circuit=candidate_circuit)
        if selected_items is not None:
            candidate_items = [it for it in candidate_items if it["matrix_item"] in sel_set]
        candidate_experiments = [exp for it in candidate_items for exp in it["experiments"]]
        candidate_results = _execute_experiment_list(
            candidate_experiments,
            cand_run_dir,
            executable=executable,
            timeout_s=timeout_s,
            max_workers=jobs,
        )

    # Compile structured comparison
    comparison_data: list[dict[str, Any]] = []
    baseline_stats = {"PASS": 0, "FAIL": 0, "INVALID": 0}
    candidate_stats = {"PASS": 0, "FAIL": 0, "INVALID": 0} if candidate_results is not None else None

    for it in baseline_items:
        item_no = it["matrix_item"]
        item_title = it["title"]
        item_desc = it["description"]
        is_info = it["informational"]

        for exp in it["experiments"]:
            exp_id = exp["id"]
            base_exp_res = baseline_results.get(exp_id, {})
            base_cond_map = {c["id"]: c for c in base_exp_res.get("conditions", [])}

            cand_exp_res = candidate_results.get(exp_id, {}) if candidate_results is not None else None
            cand_cond_map = {c["id"]: c for c in cand_exp_res.get("conditions", [])} if cand_exp_res else None

            for cond_def in exp["conditions"]:
                cid = cond_def["id"]
                base_c = base_cond_map.get(cid, {})
                base_summary = _extract_condition_summary(base_c)
                base_status = base_summary["status"]
                baseline_stats[base_status] = baseline_stats.get(base_status, 0) + 1

                cand_summary = None
                cand_status = None
                verdict = "BASELINE_ONLY"
                delta_margin = None

                if cand_cond_map is not None:
                    cand_c = cand_cond_map.get(cid, {})
                    cand_summary = _extract_condition_summary(cand_c)
                    cand_status = cand_summary["status"]
                    assert candidate_stats is not None
                    candidate_stats[cand_status] = candidate_stats.get(cand_status, 0) + 1

                    # Compute comparison verdict
                    if base_status == cand_status:
                        verdict = "UNCHANGED"
                    elif base_status in ("FAIL", "INVALID") and cand_status == "PASS":
                        verdict = "IMPROVED"
                    elif base_status == "PASS" and cand_status in ("FAIL", "INVALID"):
                        verdict = "REGRESSED"
                    elif base_status == "INVALID" and cand_status == "FAIL":
                        verdict = "IMPROVED"
                    elif base_status == "FAIL" and cand_status == "INVALID":
                        verdict = "REGRESSED"

                    if (
                        base_summary["min_margin"] is not None
                        and cand_summary["min_margin"] is not None
                    ):
                        delta_margin = cand_summary["min_margin"] - base_summary["min_margin"]

                row = {
                    "matrix_item": item_no,
                    "item_title": item_title,
                    "item_description": item_desc,
                    "experiment_id": exp_id,
                    "condition_id": cid,
                    "informational": is_info,
                    "baseline": {
                        "status": base_status,
                        "min_margin": base_summary["min_margin"],
                        "voltage_margin": base_summary["voltage_margin"],
                        "current_margin": base_summary["current_margin"],
                        "command_margin": base_summary["command_margin"],
                        "settling_time_s": base_summary["settling_time_s"],
                        "reasons": base_summary["reasons"],
                    },
                    "candidate": {
                        "status": cand_status,
                        "min_margin": cand_summary["min_margin"] if cand_summary else None,
                        "voltage_margin": cand_summary["voltage_margin"] if cand_summary else None,
                        "current_margin": cand_summary["current_margin"] if cand_summary else None,
                        "command_margin": cand_summary["command_margin"] if cand_summary else None,
                        "settling_time_s": cand_summary["settling_time_s"] if cand_summary else None,
                        "reasons": cand_summary["reasons"] if cand_summary else [],
                    } if cand_summary is not None else None,
                    "verdict": verdict,
                    "delta_margin": delta_margin,
                }
                comparison_data.append(row)

    # Determine overall status
    def _calc_overall(stats: dict[str, int]) -> str:
        if stats.get("INVALID", 0) > 0:
            return "INVALID"
        if stats.get("FAIL", 0) > 0:
            return "FAIL"
        return "PASS"

    overall_baseline = _calc_overall(baseline_stats)
    overall_candidate = _calc_overall(candidate_stats) if candidate_stats else None
    overall_matrix = overall_candidate if overall_candidate else overall_baseline

    comparison_json = {
        "schema_version": 1,
        "profile": profile,
        "timestamp": timestamp,
        "overall_status": overall_matrix,
        "baseline": {
            "channel_circuit": baseline_circuit,
            "overall_status": overall_baseline,
            "stats": baseline_stats,
        },
        "candidate": {
            "channel_circuit": candidate_circuit,
            "overall_status": overall_candidate,
            "stats": candidate_stats,
        } if candidate_circuit is not None else None,
        "comparison_rows": comparison_data,
    }

    # Write comparison JSON
    json_path = out_root / "matrix_comparison.json"
    json_path.write_text(json.dumps(comparison_json, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    # Generate Markdown Table Report
    comparison_md = _render_markdown_report(comparison_json)
    md_path = out_root / "matrix_comparison.md"
    md_path.write_text(comparison_md, encoding="utf-8")

    return {
        "output_dir": str(out_root),
        "json_path": str(json_path),
        "md_path": str(md_path),
        "overall_status": overall_matrix,
        "baseline_status": overall_baseline,
        "candidate_status": overall_candidate,
        "comparison_json": comparison_json,
        "comparison_md": comparison_md,
    }


def _render_markdown_report(data: dict[str, Any]) -> str:
    """Render structured GitHub-flavored markdown report with equal prominence per Rule 3."""
    profile = data["profile"]
    timestamp = data["timestamp"]
    base_info = data["baseline"]
    cand_info = data.get("candidate")
    rows = data["comparison_rows"]

    has_cand = cand_info is not None

    lines = [
        f"# Standard Screening Matrix Report — {profile.capitalize()} Channel",
        "",
        f"- **Generated:** `{timestamp}`",
        f"- **Baseline Circuit:** `{base_info['channel_circuit']}` (Overall: **{base_info['overall_status']}**)",
    ]
    if has_cand:
        lines.append(f"- **Candidate Circuit:** `{cand_info['channel_circuit']}` (Overall: **{cand_info['overall_status']}**)")
    lines.append("")

    # Summary Statistics Table
    lines.extend([
        "## Summary",
        "",
        "| Configuration | Total Conditions | PASS | FAIL | INVALID | Overall |",
        "|---|---|---|---|---|---|",
        f"| **Baseline** (`{base_info['channel_circuit']}`) | {len(rows)} | {base_info['stats'].get('PASS', 0)} | {base_info['stats'].get('FAIL', 0)} | {base_info['stats'].get('INVALID', 0)} | **{base_info['overall_status']}** |",
    ])
    if has_cand:
        lines.append(
            f"| **Candidate** (`{cand_info['channel_circuit']}`) | {len(rows)} | {cand_info['stats'].get('PASS', 0)} | {cand_info['stats'].get('FAIL', 0)} | {cand_info['stats'].get('INVALID', 0)} | **{cand_info['overall_status']}** |"
        )
    lines.append("")

    # Main Matrix Table
    lines.extend([
        "## Screening Matrix Comparison Table",
        "",
    ])
    if has_cand:
        lines.extend([
            "| Item | Matrix Case | Condition | Baseline | Candidate | Baseline Margin | Candidate Margin | Delta | Verdict |",
            "|---|---|---|---|---|---|---|---|---|",
        ])
    else:
        lines.extend([
            "| Item | Matrix Case | Condition | Status | Min Margin | Voltage Margin | Current Margin | Notes |",
            "|---|---|---|---|---|---|---|---|",
        ])

    def _fmt_margin(val: float | None) -> str:
        if val is None:
            return "N/A"
        return f"{val:+.3e}" if abs(val) < 0.001 or abs(val) > 1000 else f"{val:+.5f}"

    def _badge(st: str | None) -> str:
        if st == "PASS":
            return "**PASS**"
        elif st == "FAIL":
            return "**FAIL**"
        elif st == "INVALID":
            return "**INVALID**"
        return "N/A"

    for r in rows:
        item_no = r["matrix_item"]
        title = r["item_title"]
        cid = r["condition_id"]
        info_tag = " *(info)*" if r["informational"] else ""
        b_st = r["baseline"]["status"]
        b_margin = _fmt_margin(r["baseline"]["min_margin"])

        if has_cand:
            c_st = r["candidate"]["status"] if r["candidate"] else "N/A"
            c_margin = _fmt_margin(r["candidate"]["min_margin"] if r["candidate"] else None)
            delta = _fmt_margin(r["delta_margin"])
            verdict = f"**{r['verdict']}**" if r["verdict"] in ("IMPROVED", "REGRESSED") else r["verdict"]
            lines.append(
                f"| {item_no} | {title}{info_tag} | `{cid}` | {_badge(b_st)} | {_badge(c_st)} | {b_margin} | {c_margin} | {delta} | {verdict} |"
            )
        else:
            vm = _fmt_margin(r["baseline"]["voltage_margin"])
            im = _fmt_margin(r["baseline"]["current_margin"])
            notes = "Informational" if r["informational"] else ""
            lines.append(
                f"| {item_no} | {title}{info_tag} | `{cid}` | {_badge(b_st)} | {b_margin} | {vm} | {im} | {notes} |"
            )

    lines.append("")

    # Detailed Failure & Invalidation Reasons Section
    lines.extend([
        "## Detailed Observations and Findings",
        "",
    ])

    failures_found = False
    for r in rows:
        b_reasons = r["baseline"]["reasons"]
        c_reasons = r["candidate"]["reasons"] if r["candidate"] else []
        if b_reasons or c_reasons:
            failures_found = True
            lines.append(f"### Item {r['matrix_item']}: {r['item_title']} (`{r['condition_id']}`)")
            if b_reasons:
                lines.append(f"- **Baseline ({r['baseline']['status']}):**")
                for reason in b_reasons:
                    lines.append(f"  - `{reason}`")
            if c_reasons:
                lines.append(f"- **Candidate ({r['candidate']['status']}):**")
                for reason in c_reasons:
                    lines.append(f"  - `{reason}`")
            lines.append("")

    if not failures_found:
        lines.append("All conditions passed declared limits without failures or invalidations.")
        lines.append("")

    return "\n".join(lines)
