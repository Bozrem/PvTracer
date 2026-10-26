"""Behavioral DUT adapters and the common screening SPICE harness.

Only the adapter fragments in this module describe a DUT.  The Norton cell,
terminal truth sensor, command schedule, transient analysis and exported truth
columns belong to :func:`render_deck` and are shared by every adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from typing import Any, Mapping

from .source import (
    compute_source_mpp,
    derive_is_a,
    norton_mpp,
    single_diode_current_a,
    single_diode_di_dv,
    single_diode_isc_a,
    single_diode_mpp,
    single_diode_voc_v,
    thermal_voltage_v,
    validate_cell_sim03,
)


DEFAULT_SIMULATION_ROOT = Path(__file__).resolve().parents[2]


class CircuitNotFoundError(FileNotFoundError, ValueError):
    """Raised when a selected channel circuit file cannot be found."""


_TRANSFER_KEYS = {
    "command_offset_v", "voltage_gain", "voltage_offset_v",
    "voltage_tempco_v_per_c", "current_gain", "current_offset_a",
    "current_tempco_a_per_c",
}
_BASE_DEFAULTS = {
    "command_offset_v": 0.0,
    "voltage_gain": 1.0,
    "voltage_offset_v": 0.0,
    "voltage_tempco_v_per_c": 0.0,
    "current_gain": 1.0,
    "current_offset_a": 0.0,
    "current_tempco_a_per_c": 0.0,
}
_PV_NOMINAL_RDIFF = 499000.0
_PV_NOMINAL_RFB = 698000.0
_PV_NOMINAL_SHUNT_OHM = 3.01
_PV_NOMINAL_INA_GAIN = 200.0
_TANDEM_NOMINAL_RDIFF = 499000.0
_TANDEM_NOMINAL_RFB_EFFECTIVE = 174000.0
_TANDEM_NOMINAL_SHUNT_OHM = 0.511
_NOMINAL_RETURN_OHM = 0.30
_PV_HARNESS_KEYS = {"R_FORCE_LEAD", "R_CONN", "L_LEAD", "C_LEAD", "R_SENSE_LEAD", "R_SENSE_CONN"}
_PV_CONTROL_KEYS = {"SWEEP_EN", "INITIALIZE_OP"}
_PV_ALIAS_KEYS = {"RFB_PAR"}
_PV_BASE_KEYS = _PV_HARNESS_KEYS | _PV_CONTROL_KEYS | _PV_ALIAS_KEYS
_PV_KEYS = {
    "RSHUNT", "RDIFF_IN", "RFB", "RFB_PAR", "RFB_P_PAR", "RFB_N_PAR",
    "CDIFF", "RMEAS_IN", "RINT", "CINT", "RGATE", "RGS", "RSW_PD",
    "R_FORCE_LEAD", "R_CONN", "L_LEAD",
    "C_LEAD", "R_SENSE_LEAD", "R_SENSE_CONN", "SWEEP_EN", "INITIALIZE_OP",
}


def resolve_channel_circuit(channel_circuit: str, simulation_root: Path | str | None = None) -> Path:
    sim_root = Path(simulation_root).resolve() if simulation_root is not None else DEFAULT_SIMULATION_ROOT
    candidate_path = (sim_root / channel_circuit).resolve()
    if candidate_path.is_file() and candidate_path.is_relative_to(sim_root):
        return candidate_path
    if sim_root != DEFAULT_SIMULATION_ROOT:
        default_path = (DEFAULT_SIMULATION_ROOT / channel_circuit).resolve()
        if default_path.is_file() and default_path.is_relative_to(DEFAULT_SIMULATION_ROOT):
            return default_path
    raise CircuitNotFoundError(f"channel circuit file not found: {channel_circuit}")


class BoosterCircuitNotFoundError(CircuitNotFoundError):
    """Raised when a selected booster circuit file cannot be found."""


def resolve_booster_circuit(booster_circuit: str, simulation_root: Path | str | None = None) -> Path:
    sim_root = Path(simulation_root).resolve() if simulation_root is not None else DEFAULT_SIMULATION_ROOT
    candidate_path = (sim_root / booster_circuit).resolve()
    if candidate_path.is_file() and candidate_path.is_relative_to(sim_root):
        return candidate_path
    if sim_root != DEFAULT_SIMULATION_ROOT:
        default_path = (DEFAULT_SIMULATION_ROOT / booster_circuit).resolve()
        if default_path.is_file() and default_path.is_relative_to(DEFAULT_SIMULATION_ROOT):
            return default_path
    raise BoosterCircuitNotFoundError(f"booster circuit file not found: {booster_circuit}")


def get_booster_subcircuit_name(circuit_path: Path) -> str:
    try:
        text = circuit_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise BoosterCircuitNotFoundError(f"cannot read booster circuit file {circuit_path}: {exc}") from exc

    subckts: list[str] = []
    for raw_line in text.splitlines():
        match = re.match(r"^\s*\.subckt\s+([A-Za-z0-9_]+)\b", raw_line, re.IGNORECASE)
        if match:
            subckts.append(match.group(1))
    if not subckts:
        return "VCOMP_BOOSTER"
    for s in subckts:
        if "BOOSTER" in s.upper() or "VCOMP" in s.upper():
            return s
    return subckts[0]


def get_channel_circuit_parameters(circuit_path: Path) -> set[str]:
    try:
        text = circuit_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise CircuitNotFoundError(f"cannot read channel circuit file {circuit_path}: {exc}") from exc

    logical_lines: list[str] = []
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("+"):
            if logical_lines:
                logical_lines[-1] += " " + stripped[1:].strip()
        else:
            logical_lines.append(stripped)

    params: set[str] = set()

    for line in logical_lines:
        decl_match = re.match(r"^\s*\*\s*(?:CANDIDATE_)?(?:PARAMS|PARAMETERS)\s*:\s*(.*)$", line, re.IGNORECASE)
        if decl_match:
            content = decl_match.group(1)
            for item in re.split(r"[\s,]+", content.strip()):
                if not item:
                    continue
                name = item.split("=")[0].strip()
                if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                    params.add(name)

        subckt_match = re.match(r"^\.subckt\s+PVTRACER_CHANNEL\b(.*)$", line, re.IGNORECASE)
        if subckt_match:
            rest = subckt_match.group(1)
            params_match = re.search(r"\bPARAMS:\s*(.*)$", rest, re.IGNORECASE)
            if params_match:
                params_str = params_match.group(1)
                names = re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=", params_str)
                params.update(names)

    return params


@dataclass(frozen=True)
class AdapterSpec:
    id: str
    description: str
    factors: tuple[str, ...]
    limitations: tuple[str, ...]
    parameter_keys: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "description": self.description,
            "supported_factors": list(self.factors),
            "limitations": list(self.limitations),
            "parameter_keys": list(self.parameter_keys),
        }


_SPECS = {
    "ideal": AdapterSpec("ideal", "Ideal command actuator and independent voltage/current sensors.",
                         ("temperature_c (not modeled; ideal reference)", "supply_v (not electrically loaded)", "settle_s", "max_timestep_s"),
                         ("No converter quantization, mux coupling, calibration error, or supply loading.",), ()),
    "offset": AdapterSpec("offset", "Ideal actuator with explicitly offset/gain-biased independent readouts.",
                          ("temperature_c (explicit synthetic tempco)", "supply_v (not electrically loaded)"),
                          ("Synthetic transfer errors are not vendor or hardware fidelity claims.",), tuple(sorted(_TRANSFER_KEYS))),
    "slow": AdapterSpec("slow", "One-pole actuator and voltage/current readout response.",
                        ("temperature_c (explicit synthetic tempco)", "settle_s", "max_timestep_s"),
                        ("Single-pole linear dynamics only; no mux coupling or converter quantization.",),
                        tuple(sorted(_TRANSFER_KEYS | {"actuator_tau_s", "voltage_tau_s", "current_tau_s"}))),
    "compliance": AdapterSpec("compliance", "Ideal actuator clipped at explicit voltage bounds.",
                              ("temperature_c (explicit synthetic tempco)", "supply_v (not electrically loaded)"),
                              ("Bounds are explicit behavioral limits, not analog rail or protection-controller models.",),
                              tuple(sorted(_TRANSFER_KEYS | {"compliance_min_v", "compliance_max_v"}))),
    "pvtracer-perovskite": AdapterSpec("pvtracer-perovskite", "Existing PvTracer perovskite channel with INA190A4 current readout.",
                                       ("temperature_c (.temp only; device model temperature effects omitted)", "supply_v (applied to the channel and INA190 supply)", "settle_s", "max_timestep_s"),
                                       ("VCOMP is fixed at 0.25 V with a fixed harness return; no ADC/DAC quantization, multiplexed coupling, full calibration, or qualified accuracy claim.",
                                        "INA190A4 temperature effects are omitted. TI's SPICE model cautions that it may not match published behavior below 5 V, while the silicon datasheet specifies 1.7 V to 5.5 V.",
                                        "INITIALIZE_OP=0 (default) starts the real-channel transient with ngspice UIC; INITIALIZE_OP=1 omits UIC only and does not establish a valid DC operating point or grant AC-analysis credit.",
                                        "Accessible-node bypass-current correction is diagnostic-only: it uses a fixed nominal decoder and a modeled return common-mode estimate."),
                                       tuple(sorted(_PV_KEYS))),
    "pvtracer-tandem": AdapterSpec("pvtracer-tandem", "PvTracer tandem channel with two 348 kohm feedback branches in parallel and INA190A4 current readout.",
                                    ("temperature_c (.temp only; device model temperature effects omitted)", "supply_v (applied to the channel and INA190 supply)", "settle_s", "max_timestep_s"),
                                    ("VCOMP is fixed at 0.25 V with a fixed harness return; no ADC/DAC quantization, multiplexed coupling, or qualified accuracy claim.",
                                     "INA190A4 temperature effects are omitted. TI's SPICE model cautions that it may not match published behavior below 5 V.",
                                     "INITIALIZE_OP=0 (default) starts the real-channel transient with ngspice UIC; INITIALIZE_OP=1 omits UIC only and does not establish a valid DC operating point or grant AC-analysis credit.",
                                     "Accessible-node bypass-current correction is diagnostic-only and estimates cell common mode as VCOMP minus shunt current times a fixed 0.30 ohm return path."),
                                    tuple(sorted(_PV_KEYS))),
}


def list_adapters() -> list[dict[str, Any]]:
    """Return JSON-compatible metadata for all built-in adapters."""
    return [_SPECS[key].to_dict() for key in _SPECS]


def get_adapter(adapter_id: str) -> AdapterSpec:
    try:
        return _SPECS[adapter_id]
    except (KeyError, TypeError) as exc:
        raise ValueError(f"unknown screening adapter: {adapter_id!r}") from exc


def adapter_metadata(adapter: AdapterSpec | str) -> dict[str, Any]:
    spec = get_adapter(adapter) if isinstance(adapter, str) else adapter
    return spec.to_dict()


def validate_parameters(
    experiment: Mapping[str, Any],
    condition: Mapping[str, Any],
    simulation_root: Path | str | None = None,
) -> dict[str, float]:
    """Merge adapter defaults, experiment-level and condition-level overrides.

    Condition overrides take precedence. Values are validated before any SPICE
    source text is built, preventing malformed numbers from becoming netlist code.
    """
    adapter_id = experiment["adapter"]
    spec = get_adapter(adapter_id)
    merged: dict[str, Any] = dict(_BASE_DEFAULTS) if adapter_id in {"offset", "slow", "compliance"} else {}
    if adapter_id == "slow":
        merged.update(actuator_tau_s=0.0, voltage_tau_s=0.0, current_tau_s=0.0)
    if adapter_id == "compliance":
        merged.update(compliance_min_v=0.0, compliance_max_v=1.5)
    if adapter_id in {"pvtracer-perovskite", "pvtracer-tandem"}:
        merged = {}
    merged.update(experiment.get("adapter_parameters", {}))
    merged.update(condition.get("parameters", {}))
    if adapter_id in {"pvtracer-perovskite", "pvtracer-tandem"}:
        channel_circuit = experiment.get("channel_circuit", "circuits/channel.cir")
        circuit_path = resolve_channel_circuit(channel_circuit, simulation_root)
        subckt_keys = get_channel_circuit_parameters(circuit_path)
        allowed = _PV_BASE_KEYS | subckt_keys

        booster_circuit = experiment.get("booster_circuit", "ideal")
        if booster_circuit is not None and booster_circuit != "ideal":
            resolve_booster_circuit(booster_circuit, simulation_root)
    else:
        allowed = set(spec.parameter_keys)
    unknown = set(merged) - allowed
    if unknown:
        raise ValueError(f"unsupported parameters for {adapter_id}: {', '.join(sorted(unknown))}")
    result: dict[str, float] = {}
    for key, value in merged.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
            raise ValueError(f"adapter parameter {key!r} must be a finite number")
        result[key] = float(value)
    for key in ("voltage_gain", "current_gain"):
        if key in result and result[key] <= 0:
            raise ValueError(f"{key} must be positive")
    for key in ("actuator_tau_s", "voltage_tau_s", "current_tau_s"):
        if key in result and result[key] < 0:
            raise ValueError(f"{key} must be nonnegative")
    if "compliance_min_v" in result and result.get("compliance_min_v", 0) >= result.get("compliance_max_v", 1.5):
        raise ValueError("compliance_min_v must be less than compliance_max_v")
    if "SWEEP_EN" in result and result["SWEEP_EN"] not in (0.0, 1.0):
        raise ValueError("SWEEP_EN must be exactly 0 (hold) or 1 (sweep)")
    if "INITIALIZE_OP" in result and result["INITIALIZE_OP"] not in (0.0, 1.0):
        raise ValueError("INITIALIZE_OP must be exactly 0 (UIC) or 1 (no UIC)")
    nonnegative = {"CDIFF", "CINT", "CJ", "C_LEAD", "L_LEAD", "SWEEP_EN", "INITIALIZE_OP", "R_SOURCE", "C_PLUS", "RZERO", "CHF"}
    for key, value in result.items():
        if adapter_id in {"pvtracer-perovskite", "pvtracer-tandem"} and (key in allowed or key in _PV_KEYS):
            is_nonneg = key in nonnegative or key.startswith(("C", "L", "R_"))
            if is_nonneg and value < 0:
                raise ValueError(f"{key} must be nonnegative")
            elif not is_nonneg and value <= 0:
                raise ValueError(f"{key} must be positive")
    return result


def _num(value: float) -> str:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("SPICE values must be finite")
    return f"{value:.15g}"


def _pwl(schedule: Mapping[str, Any]) -> str:
    pairs = schedule.get("pwl")
    if not isinstance(pairs, list) or len(pairs) < 2:
        raise ValueError("schedule.pwl must contain at least two (time, voltage) pairs")
    flattened = []
    last = -math.inf
    for pair in pairs:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("each PWL entry must be a (time_s, voltage_v) pair")
        t, v = pair
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in (t, v)):
            raise ValueError("PWL times and voltages must be finite numbers")
        if t < last:
            raise ValueError("PWL times must be nondecreasing")
        last = t
        flattened.extend((_num(t), _num(v)))
    return " ".join(flattened)


def _generic_adapter(spec: AdapterSpec, p: Mapping[str, float], temp_c: float) -> str:
    vtc = p.get("voltage_tempco_v_per_c", 0.0) * (temp_c - 25.0) + p.get("voltage_offset_v", 0.0)
    itc = p.get("current_tempco_a_per_c", 0.0) * (temp_c - 25.0) + p.get("current_offset_a", 0.0)
    cmd_offset = p.get("command_offset_v", 0.0)
    act_tau = p.get("actuator_tau_s", 0.0)
    if spec.id == "compliance":
        cmd_expr = f"min(max(V(command_v)+({_num(cmd_offset)}),({_num(p['compliance_min_v'])})),({_num(p['compliance_max_v'])}))"
        lines = [f"B_ACT act_cmd_v 0 V={{{cmd_expr}}}"]
    elif spec.id == "slow" and act_tau > 0:
        lines = [f"R_ACT_LPF command_v act_cmd_v 1k", f"C_ACT_LPF act_cmd_v 0 {_num(act_tau/1000)}"]
        if cmd_offset:
            lines += [f"B_ACT_OFFSET act_cmd_shifted 0 V={{V(act_cmd_v)+({_num(cmd_offset)})}}"]
            act_node = "act_cmd_shifted"
        else:
            act_node = "act_cmd_v"
    else:
        lines = [f"B_ACT act_cmd_v 0 V={{V(command_v)+({_num(cmd_offset)})}}"]
    if spec.id != "slow" or act_tau <= 0:
        act_node = "act_cmd_v"
    # The zero-volt DUT sensor is independent of the common terminal truth sensor.
    lines += ["V_RETURN cell_n 0 DC 0", "V_ADAPTER_CURRENT dut_plus actuator_p DC 0", f"E_ACT actuator_p cell_n VALUE={{V({act_node})}}"]
    vv_gain = p.get("voltage_gain", 1.0)
    ii_gain = p.get("current_gain", 1.0)
    if spec.id == "slow" and p.get("voltage_tau_s", 0.0) > 0:
        tau = p["voltage_tau_s"]
        lines += [f"E_VRAW voltage_raw 0 VALUE={{({_num(vv_gain)})*(V(cell_p)-V(cell_n))+({_num(vtc)})}}",
                  "R_VLPF voltage_raw reported_v 1k", f"C_VLPF reported_v 0 {_num(tau/1000)}"]
    else:
        lines += [f"E_VREAD reported_v 0 VALUE={{({_num(vv_gain)})*(V(cell_p)-V(cell_n))+({_num(vtc)})}}"]
    if spec.id == "slow" and p.get("current_tau_s", 0.0) > 0:
        tau = p["current_tau_s"]
        lines += [f"E_IRAW current_raw 0 VALUE={{({_num(ii_gain)})*I(V_ADAPTER_CURRENT)+({_num(itc)})}}",
                  "R_ILPF current_raw reported_i 1k", f"C_ILPF reported_i 0 {_num(tau/1000)}"]
    else:
        lines += [f"E_IREAD reported_i 0 VALUE={{({_num(ii_gain)})*I(V_ADAPTER_CURRENT)+({_num(itc)})}}"]
    return "\n".join(lines)


def _pv_adapter(
    p: Mapping[str, float],
    simulation_root: Path,
    supply_v: float,
    *,
    tandem: bool = False,
    channel_circuit: str = "circuits/channel.cir",
    booster_circuit: str = "ideal",
) -> str:
    # Circuit defaults follow the audited stuffing configuration. Decoder and
    # command coefficients below remain frozen independently of physical values.
    profile = "tandem" if tandem else "perovskite"
    configured = json.loads((simulation_root / "config/channels.json").read_text())["profiles"][profile]["parameters"]
    channel_keys = (
        "RSHUNT", "RDIFF_IN", "RFB", "RFB_PAR", "RFB_P_PAR", "RFB_N_PAR",
        "CDIFF", "RMEAS_IN", "RINT", "CINT", "RGATE", "RGS", "RSW_PD",
    )
    defaults = {key: configured[key] for key in channel_keys}
    defaults.update({"R_FORCE_LEAD": 0.25,
        "R_CONN": 0.025, "L_LEAD": 50e-9, "C_LEAD": 25e-12,
        "R_SENSE_LEAD": 0.25, "R_SENSE_CONN": 0.025,
    })
    defaults = validate_parameters(
        {
            "adapter": f"pvtracer-{profile}",
            "channel_circuit": channel_circuit,
            "booster_circuit": booster_circuit,
            "adapter_parameters": defaults,
        },
        {"parameters": {}},
        simulation_root=simulation_root,
    )
    actual = defaults | dict(p)
    if "RFB_PAR" in p:
        # Preserve the shared channel's alias semantics. Explicit branch values
        # override the alias; otherwise a tolerance on the common parallel
        # resistor must affect both feedback branches.
        actual["RFB_P_PAR"] = p.get("RFB_P_PAR", p["RFB_PAR"])
        actual["RFB_N_PAR"] = p.get("RFB_N_PAR", p["RFB_PAR"])

    channel_path = resolve_channel_circuit(channel_circuit, simulation_root)

    model_paths = [simulation_root / "models/OPAx333.LIB", simulation_root / "models/dmn2024.lib",
                   simulation_root / "models/ina190a4.lib", channel_path,
                   simulation_root / "subcircuits/harness.cir"]
    booster_instance_lines = []
    if booster_circuit is not None and booster_circuit != "ideal":
        booster_path = resolve_booster_circuit(booster_circuit, simulation_root)
        booster_text = booster_path.read_text(encoding="utf-8")
        if "OPA2310.lib" not in booster_text:
            model_paths.append(simulation_root / "models/OPA2310.lib")
        model_paths.append(booster_path)
        booster_subckt = get_booster_subcircuit_name(booster_path)
        booster_instance_lines.append(f"X_BOOSTER 3V3 VBIAS VCOMP {booster_subckt}")

    includes = "\n".join(f'.include "{path.resolve()}"' for path in model_paths)

    baseline_channel_keys = (
        "RSHUNT", "RDIFF_IN", "RFB", "RFB_PAR", "RFB_P_PAR", "RFB_N_PAR", "CDIFF",
        "RMEAS_IN", "RINT", "CINT", "RGATE", "RGS", "RSW_PD",
    )
    extra_keys = [
        k for k in sorted(actual)
        if k not in baseline_channel_keys and k not in _PV_HARNESS_KEYS and k not in _PV_CONTROL_KEYS and k != "VAC_INJ"
    ]
    channel_param_keys = list(baseline_channel_keys) + extra_keys
    params = " ".join(f"{key}={_num(actual[key])}" for key in channel_param_keys)

    harness_params = " ".join(f"{key}={_num(actual[key])}" for key in (
        "R_FORCE_LEAD", "R_CONN", "L_LEAD", "C_LEAD", "R_SENSE_LEAD", "R_SENSE_CONN"))
    nominal_shunt = _TANDEM_NOMINAL_SHUNT_OHM if tandem else _PV_NOMINAL_SHUNT_OHM
    nominal_branch_current = f"(V(IMEAS)-0.250)/({_num(_PV_NOMINAL_INA_GAIN)}*{_num(nominal_shunt)})"
    nominal_feedback = _TANDEM_NOMINAL_RFB_EFFECTIVE if tandem else _PV_NOMINAL_RFB
    nominal_rdiff = _TANDEM_NOMINAL_RDIFF if tandem else _PV_NOMINAL_RDIFF
    lines = [
        includes,
        f"V_BIAS VBIAS 0 DC 0.250", f"V_3V3 3V3 0 DC {_num(supply_v)}", f"V_SWEEP_EN SWEEP_EN 0 DC {_num(p.get('SWEEP_EN', 0.0) * supply_v)}",
        "V_SET VSET 0 PWL (0 0)",
        "V_ISHUNT dut_plus force_p_cell DC 0", "V_ISENSE dut_plus sense_p_cell DC 0",
        f"X_HARNESS FORCE_P VCOMP SENSE_P SENSE_N force_p_cell cell_n sense_p_cell cell_n HARNESS_KELVIN {harness_params}",
        f"X_CHANNEL FORCE_P VCOMP SENSE_P SENSE_N VSET SWEEP_EN 3V3 VBIAS VMEAS SERVO_OUT GATE_INJ GATE SOURCE DRAIN PVTRACER_CHANNEL {params} VAC_INJ=0",
        "X_INA190 FORCE_P DRAIN IMEAS VBIAS 3V3 3V3 0 INA190A4",
    ]
    lines.extend(booster_instance_lines)
    lines.extend([
        # The decoder is deliberately frozen at nominal values. Return common mode
        # is estimated from VCOMP and the nominal force-return resistance.
        f"E_VREAD reported_v 0 VALUE={{(V(VMEAS)-0.250)*({_num(_TANDEM_NOMINAL_RDIFF if tandem else _PV_NOMINAL_RDIFF)}/{_num(_TANDEM_NOMINAL_RFB_EFFECTIVE if tandem else _PV_NOMINAL_RFB)})}}",
        f"E_IREAD reported_i 0 VALUE={{{nominal_branch_current}+(V(reported_v)+V(VCOMP)-({nominal_branch_current})*{_num(_NOMINAL_RETURN_OHM)}-0.250)/({_num(nominal_rdiff)}+{_num(nominal_feedback)})}}",
        "",
    ])
    return "\n".join(lines)


def render_deck(experiment: Mapping[str, Any], condition: Mapping[str, Any], schedule: Mapping[str, Any], simulation_root: Path) -> str:
    """Render one complete ngspice deck without writing files or running tools."""
    adapter_id = experiment["adapter"]
    spec = get_adapter(adapter_id)
    simulation_root = Path(simulation_root)
    p = validate_parameters(experiment, condition, simulation_root=simulation_root)
    source = experiment["source"]
    kind = source.get("kind", "norton")
    if kind not in ("norton", "single_diode"):
        raise ValueError(f"unsupported source kind: {kind!r}")

    if kind == "norton":
        isc = source["isc_a"]
        resistance = source["resistance_ohm"]
        capacitance = source.get("capacitance_f", 0.0)
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in (isc, resistance, capacitance)) or resistance <= 0 or capacitance < 0:
            raise ValueError("source requires finite Isc, positive resistance and nonnegative capacitance")
    else:  # single_diode
        iph = source["iph_a"]
        rsh = source["rsh_ohm"]
        rs = source.get("rs_ohm", 0.0)
        capacitance = source.get("capacitance_f", 0.0)
        is_a = source.get("is_a")
        n = source.get("n", 1.0)
        voc = source.get("voc_v")

        for name, val in (("iph_a", iph), ("rsh_ohm", rsh), ("rs_ohm", rs), ("capacitance_f", capacitance)):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                raise ValueError(f"source {name} must be finite")
        if iph <= 0 or rsh <= 0 or rs < 0 or capacitance < 0:
            raise ValueError("source requires positive Iph, positive Rsh, nonnegative Rs and nonnegative capacitance")

        if is_a is None and voc is None:
            raise ValueError("source (single_diode) requires either 'is_a' and 'n' or 'voc_v'")

        if n is not None and (isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) or n <= 0):
            raise ValueError("source n must be positive and finite")

        if is_a is not None:
            if isinstance(is_a, bool) or not isinstance(is_a, (int, float)) or not math.isfinite(is_a) or is_a <= 0:
                raise ValueError("source is_a must be positive and finite")
        else:
            if isinstance(voc, bool) or not isinstance(voc, (int, float)) or not math.isfinite(voc) or voc <= 0:
                raise ValueError("source voc_v must be positive and finite")
            is_a = derive_is_a(iph, voc, rsh, n=n)

    temp = condition["temperature_c"]
    max_step = condition["max_timestep_s"]
    stop = schedule["stop_s"]
    for name, value in (("temperature_c", temp), ("max_timestep_s", max_step), ("stop_s", stop)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{name} must be finite")
    if max_step <= 0 or stop <= 0:
        raise ValueError("max timestep and stop time must be positive")
    command = _pwl(schedule)
    real_adapter = adapter_id in {"pvtracer-perovskite", "pvtracer-tandem"}
    tandem = adapter_id == "pvtracer-tandem"
    booster_circuit = experiment.get("booster_circuit", "ideal")
    if real_adapter:
        channel_circuit = experiment.get("channel_circuit", "circuits/channel.cir")
        supply = condition.get("supply_v")
        if isinstance(supply, bool) or not isinstance(supply, (int, float)) or not math.isfinite(supply) or supply <= 0:
            raise ValueError("condition.supply_v must be a finite positive number")
        device = _pv_adapter(
            p, simulation_root, float(supply),
            tandem=tandem, channel_circuit=channel_circuit, booster_circuit=booster_circuit,
        )
    else:
        device = _generic_adapter(spec, p, float(temp))
    # For the real channel, the shared schedule drives VSET; for synthetic DUTs
    # it drives the exposed command node.  The cell and truth probe are identical.
    common_command = f"V_COMMAND command_v 0 PWL ({command})"
    if real_adapter:
        nominal_feedback = _TANDEM_NOMINAL_RFB_EFFECTIVE if tandem else _PV_NOMINAL_RFB
        nominal_ratio = nominal_feedback / _PV_NOMINAL_RDIFF
        setpoint_pwl = " ".join(
            f"{_num(time)} {_num(0.250 + nominal_ratio * voltage)}"
            for time, voltage in schedule["pwl"]
        )
        device = device.replace("V_SET VSET 0 PWL (0 0)", f"V_SET VSET 0 PWL ({setpoint_pwl})")
    if kind == "norton":
        c_line = f"C_CELL cell_p cell_n {_num(capacitance)}" if capacitance > 0 else ""
        cell_comment = "* Shared Norton cell: I(V)=I0-V/R; source and truth are common to every adapter."
        cell_deck = f"""I_CELL cell_n cell_p DC {_num(float(isc))}
R_CELL cell_p cell_n {_num(float(resistance))}
{c_line}"""
    else:
        int_node = "cell_int" if rs > 0 else "cell_p"
        rs_line = f"\nR_S cell_p cell_int {_num(float(rs))}" if rs > 0 else ""
        c_line = f"\nC_CELL {int_node} cell_n {_num(capacitance)}" if capacitance > 0 else ""
        cell_comment = "* Shared single-diode cell: source and truth are common to every adapter."
        cell_deck = f"""I_PH cell_n {int_node} DC {_num(float(iph))}
R_SH {int_node} cell_n {_num(float(rsh))}
D_CELL {int_node} cell_n D_CELL_MODEL
.model D_CELL_MODEL D (IS={_num(float(is_a))} N={_num(float(n))}){rs_line}{c_line}"""
    use_real_booster = real_adapter and booster_circuit is not None and booster_circuit != "ideal"
    vcomp_line = "" if use_real_booster else f"V_VCOMP VCOMP 0 DC {_num(0.250 if real_adapter else 0.0)}\n"
    initialize_op = p.get("INITIALIZE_OP", 0.0) if real_adapter else 0.0
    uic = " uic" if real_adapter and initialize_op == 0.0 else ""
    if real_adapter:
        initialization_comment = (
            f"* INITIALIZE_OP={int(initialize_op)}: "
            + ("transient with UIC; operating point skipped."
               if initialize_op == 0.0 else
               "transient without UIC only; no DC-validity or AC-analysis credit implied.")
        )
    else:
        initialization_comment = "* Synthetic adapter transient initialization."
    text = f"""* Screening adapter: {adapter_id}
{cell_comment}
{initialization_comment}
.options numdgt=15 method=gear reltol=1e-3
.temp {_num(float(temp))}
{cell_deck}
V_TRUTH cell_p dut_plus DC 0
{vcomp_line}{common_command}
{device}
.control
set numdgt=15
set wr_vecnames
set wr_singlescale
tran {_num(float(max_step))} {_num(float(stop))} 0 {_num(float(max_step))}{uic}
let truth_v = v(dut_plus)-v(cell_n)
let truth_i = i(V_TRUTH)
let command_v = v(command_v)
let reported_v = v(reported_v)
let reported_i = v(reported_i)
{"let diag_vmeas = v(VMEAS)" if real_adapter else ""}
{"let diag_servo = v(SERVO_OUT)" if real_adapter else ""}
{"let diag_gate = v(GATE)" if real_adapter else ""}
{"let diag_source = v(SOURCE)" if real_adapter else ""}
{"let diag_drain = v(DRAIN)" if real_adapter else ""}
{"let diag_force_p = v(FORCE_P)" if real_adapter else ""}
wrdata trace.dat command_v truth_v truth_i reported_v reported_i{" diag_vmeas diag_servo diag_gate diag_source diag_drain diag_force_p" if real_adapter else ""}
quit
.endc
.end
"""
    return text

