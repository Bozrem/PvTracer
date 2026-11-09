"""Strict, JSON-compatible screening experiment contract (schema version 1)."""
from __future__ import annotations

import math
from pathlib import Path
import re
from collections.abc import Mapping
from typing import Any


from .source import derive_is_a, single_diode_isc_a, single_diode_voc_v


class ContractError(ValueError):
    """Raised when an experiment or condition violates the screening contract."""


_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_TOP_KEYS = {
    "schema_version", "id", "adapter", "description", "source", "protocol",
    "conditions", "limits", "adapter_parameters", "channel_circuit", "booster_circuit",
    "isc_extrapolation", "isc_mode", "isc_fit_points_k", "isc_fit_voltage_max_v",
    "isc_extrapolation_distance_max_v", "isc_max_extrapolation_distance_v",
    "isc_final_voltage_min_v", "isc_final_voltage_max_v", "current_full_scale_a",
}
_NORTON_KEYS = {"kind", "isc_a", "resistance_ohm", "capacitance_f"}
_SINGLE_DIODE_KEYS = {
    "kind", "iph_a", "is_a", "n", "voc_v", "rs_ohm", "rsh_ohm",
    "capacitance_f", "isc_a",
}
_SOURCE_KEYS = _NORTON_KEYS | _SINGLE_DIODE_KEYS
_PROTOCOL_KEYS = {
    "initial_voltage_v", "commands_v", "precondition_s", "point_period_s",
    "transition_s", "sample_offsets_s",
}
_CONDITION_KEYS = {
    "id", "temperature_c", "supply_v", "settle_s", "max_timestep_s", "seed", "parameters",
}
_LIMIT_KEYS = {
    "voltage_readout_v", "current_readout_a", "command_v", "isc_a",
    "sampled_pmax_w", "raw_voltage_readout_v", "raw_current_readout_a",
    "terminal_min_v", "terminal_max_v", "settling_band_v", "settling_limit_s",
    "settling_current_band_a", "late_window_s", "settling_target",
    "isc_extrapolation", "isc_mode", "isc_fit_points_k", "isc_fit_voltage_max_v",
    "isc_extrapolation_distance_max_v", "isc_max_extrapolation_distance_v",
    "isc_final_voltage_v", "isc_final_voltage_min_v", "isc_final_voltage_max_v",
    "current_full_scale_a",
}
_ALLOWANCE_KEYS = {"absolute", "relative"}


def _mapping(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ContractError(f"{where} must be a mapping")
    result = dict(value)
    if any(not isinstance(k, str) for k in result):
        raise ContractError(f"{where} keys must be strings")
    return result


def _keys(obj: dict[str, Any], allowed: set[str], required: set[str], where: str) -> None:
    unknown = sorted(set(obj) - allowed)
    missing = sorted(required - set(obj))
    if unknown:
        raise ContractError(f"{where} has unknown key(s): {', '.join(unknown)}")
    if missing:
        raise ContractError(f"{where} is missing required key(s): {', '.join(missing)}")


def _number(value: Any, where: str, *, minimum: float | None = None, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ContractError(f"{where} must be a number (booleans are not numbers)")
    number = float(value)
    if not math.isfinite(number):
        raise ContractError(f"{where} must be finite")
    if positive and number <= 0:
        raise ContractError(f"{where} must be greater than zero")
    if minimum is not None and number < minimum:
        raise ContractError(f"{where} must be at least {minimum}")
    return number


def _json_value(value: Any, where: str) -> Any:
    """Validate and copy a JSON-compatible value; reject NaN/Infinity and tuples."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ContractError(f"{where} must contain only finite numbers")
        return value
    if isinstance(value, list):
        return [_json_value(v, f"{where}[{i}]") for i, v in enumerate(value)]
    if isinstance(value, Mapping):
        obj = _mapping(value, where)
        return {k: _json_value(v, f"{where}.{k}") for k, v in obj.items()}
    raise ContractError(f"{where} must contain only JSON-compatible values")


def _path_id(value: Any, where: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value) or value in {".", ".."}:
        raise ContractError(f"{where} must be a path-safe identifier (letters, digits, _, ., -)")
    return value


def _safe_relative_path(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{where} must be a non-empty relative path string")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise ContractError(f"{where} must stay inside its root: {value!r}")
    return path.as_posix()


def _allowance(value: Any, where: str) -> dict[str, float]:
    obj = _mapping(value, where)
    _keys(obj, _ALLOWANCE_KEYS, _ALLOWANCE_KEYS, where)
    return {
        "absolute": _number(obj["absolute"], f"{where}.absolute", minimum=0),
        "relative": _number(obj["relative"], f"{where}.relative", minimum=0),
    }


def normalize_experiment(mapping: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize a v1 experiment. Safe to call repeatedly on its result.

    Defaults are frozen for descriptive/neutral values only: empty description,
    zero cell capacitance, zero initial command voltage, zero precondition, and a
    single sample at offset zero. Commands, source Isc/resistance, protocol periods
    and transition, condition operating/timing values, and required limits must be
    supplied explicitly.
    """
    exp = _mapping(mapping, "experiment")
    _keys(exp, _TOP_KEYS, {"schema_version", "id", "adapter", "source", "protocol", "conditions", "limits"}, "experiment")
    if isinstance(exp["schema_version"], bool) or exp["schema_version"] != 1:
        raise ContractError("schema_version must be 1")
    channel_circuit = exp.get("channel_circuit", "circuits/channel.cir")
    booster_circuit_raw = exp.get("booster_circuit", "ideal")
    if booster_circuit_raw is None or booster_circuit_raw == "ideal":
        booster_circuit = "ideal"
    else:
        booster_circuit = _safe_relative_path(booster_circuit_raw, "booster_circuit")
    out: dict[str, Any] = {
        "schema_version": 1,
        "id": _path_id(exp["id"], "id"),
        "adapter": _path_id(exp["adapter"], "adapter"),
        "channel_circuit": _safe_relative_path(channel_circuit, "channel_circuit"),
        "booster_circuit": booster_circuit,
        "description": exp.get("description", ""),
    }
    if not isinstance(out["description"], str):
        raise ContractError("description must be a string")

    source = _mapping(exp["source"], "source")
    kind = source.get("kind", "norton")
    if not isinstance(kind, str):
        raise ContractError("source.kind must be a string")
    if kind == "diode":
        kind = "single_diode"
    if kind not in ("norton", "single_diode"):
        raise ContractError(f"unsupported source.kind: {kind!r}")

    if kind == "norton":
        _keys(source, _NORTON_KEYS, {"isc_a", "resistance_ohm"}, "source")
        out["source"] = {
            "kind": "norton",
            "isc_a": _number(source["isc_a"], "source.isc_a", minimum=0),
            "resistance_ohm": _number(source["resistance_ohm"], "source.resistance_ohm", positive=True),
            "capacitance_f": _number(source.get("capacitance_f", 0), "source.capacitance_f", minimum=0),
        }
    else:  # single_diode
        _keys(source, _SINGLE_DIODE_KEYS, {"iph_a", "rsh_ohm"}, "source")
        iph = _number(source["iph_a"], "source.iph_a", positive=True)
        rsh = _number(source["rsh_ohm"], "source.rsh_ohm", positive=True)
        rs = _number(source.get("rs_ohm", 0.0), "source.rs_ohm", minimum=0)
        cap = _number(source.get("capacitance_f", 0.0), "source.capacitance_f", minimum=0)

        has_is = "is_a" in source
        has_voc = "voc_v" in source
        has_n = "n" in source

        if not has_is and not has_voc:
            raise ContractError("source (single_diode) requires either 'is_a' and 'n' or 'voc_v'")

        if has_is and not has_n:
            raise ContractError("source (single_diode) with 'is_a' requires 'n'")

        n = _number(source.get("n", 1.0), "source.n", positive=True)

        if has_is:
            is_a = _number(source["is_a"], "source.is_a", positive=True)
            if has_voc:
                voc = _number(source["voc_v"], "source.voc_v", positive=True)
            else:
                voc = single_diode_voc_v({"iph_a": iph, "is_a": is_a, "n": n, "rs_ohm": rs, "rsh_ohm": rsh})
        else:
            voc = _number(source["voc_v"], "source.voc_v", positive=True)
            try:
                is_a = derive_is_a(iph, voc, rsh, n=n)
            except ValueError as exc:
                raise ContractError(f"unphysical single-diode parameters: {exc}") from exc

        isc_a = single_diode_isc_a({"iph_a": iph, "is_a": is_a, "n": n, "rs_ohm": rs, "rsh_ohm": rsh})

        out["source"] = {
            "kind": "single_diode",
            "iph_a": iph,
            "is_a": is_a,
            "n": n,
            "voc_v": voc,
            "rs_ohm": rs,
            "rsh_ohm": rsh,
            "capacitance_f": cap,
            "isc_a": isc_a,
        }

    protocol = _mapping(exp["protocol"], "protocol")
    _keys(protocol, _PROTOCOL_KEYS, {"commands_v", "point_period_s", "transition_s"}, "protocol")
    commands = protocol["commands_v"]
    if not isinstance(commands, list) or not commands:
        raise ContractError("protocol.commands_v must be a non-empty list")
    out["protocol"] = {
        "initial_voltage_v": _number(protocol.get("initial_voltage_v", 0), "protocol.initial_voltage_v"),
        "commands_v": [_number(v, f"protocol.commands_v[{i}]") for i, v in enumerate(commands)],
        "precondition_s": _number(protocol.get("precondition_s", 0), "protocol.precondition_s", minimum=0),
        "point_period_s": _number(protocol["point_period_s"], "protocol.point_period_s", positive=True),
        "transition_s": _number(protocol["transition_s"], "protocol.transition_s", positive=True),
        "sample_offsets_s": [],
    }
    offsets = protocol.get("sample_offsets_s", [0])
    if not isinstance(offsets, list) or not offsets:
        raise ContractError("protocol.sample_offsets_s must be a non-empty list")
    out["protocol"]["sample_offsets_s"] = [
        _number(v, f"protocol.sample_offsets_s[{i}]", minimum=0) for i, v in enumerate(offsets)
    ]
    if any(b <= a for a, b in zip(out["protocol"]["sample_offsets_s"], out["protocol"]["sample_offsets_s"][1:])):
        raise ContractError("protocol.sample_offsets_s must be strictly increasing")
    if out["protocol"]["transition_s"] >= out["protocol"]["point_period_s"]:
        raise ContractError("protocol.transition_s must be shorter than point_period_s")

    conditions = exp["conditions"]
    if not isinstance(conditions, list) or not conditions:
        raise ContractError("conditions must be a non-empty list")
    normalized_conditions = []
    seen = set()
    for i, raw in enumerate(conditions):
        where = f"conditions[{i}]"
        c = _mapping(raw, where)
        _keys(c, _CONDITION_KEYS, {"id", "temperature_c", "supply_v", "settle_s", "max_timestep_s"}, where)
        cid = _path_id(c["id"], f"{where}.id")
        if cid in seen:
            raise ContractError(f"duplicate condition id: {cid}")
        seen.add(cid)
        parameters = _json_value(c.get("parameters", {}), f"{where}.parameters")
        if not isinstance(parameters, dict):
            raise ContractError(f"{where}.parameters must be a mapping")
        seed = c.get("seed", 0)
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ContractError(f"{where}.seed must be an integer")
        cond = {
            "id": cid,
            "temperature_c": _number(c["temperature_c"], f"{where}.temperature_c", minimum=-273.15),
            "supply_v": _number(c["supply_v"], f"{where}.supply_v", minimum=0),
            "settle_s": _number(c["settle_s"], f"{where}.settle_s", minimum=0),
            "max_timestep_s": _number(c["max_timestep_s"], f"{where}.max_timestep_s", positive=True),
            "seed": seed,
            "parameters": parameters,
        }
        normalized_conditions.append(cond)
    out["conditions"] = normalized_conditions

    limits = _mapping(exp["limits"], "limits")
    _keys(limits, _LIMIT_KEYS, {"voltage_readout_v", "current_readout_a", "command_v"}, "limits")
    normalized_limits: dict[str, Any] = {}
    for key in ("voltage_readout_v", "current_readout_a", "command_v", "isc_a", "sampled_pmax_w", "raw_voltage_readout_v", "raw_current_readout_a"):
        if key in limits:
            normalized_limits[key] = _allowance(limits[key], f"limits.{key}")
    for key in ("terminal_min_v", "terminal_max_v", "settling_band_v", "settling_limit_s"):
        if key in limits:
            normalized_limits[key] = _number(limits[key], f"limits.{key}", minimum=0 if key in {"settling_band_v", "settling_limit_s"} else None)
    for key in ("settling_current_band_a", "late_window_s", "isc_fit_voltage_max_v", "isc_extrapolation_distance_max_v", "isc_max_extrapolation_distance_v", "current_full_scale_a"):
        if key in limits:
            normalized_limits[key] = _number(limits[key], f"limits.{key}", minimum=0)
    for key in ("isc_final_voltage_min_v", "isc_final_voltage_max_v"):
        if key in limits:
            normalized_limits[key] = _number(limits[key], f"limits.{key}")
    if "isc_fit_points_k" in limits:
        normalized_limits["isc_fit_points_k"] = int(_number(limits["isc_fit_points_k"], "limits.isc_fit_points_k", minimum=2))
    if "isc_extrapolation" in limits:
        if not isinstance(limits["isc_extrapolation"], bool):
            raise ContractError("limits.isc_extrapolation must be a boolean")
        normalized_limits["isc_extrapolation"] = limits["isc_extrapolation"]
    if "isc_mode" in limits:
        normalized_limits["isc_mode"] = str(limits["isc_mode"])
    if "settling_target" in limits:
        normalized_limits["settling_target"] = str(limits["settling_target"])
    if "isc_final_voltage_v" in limits:
        normalized_limits["isc_final_voltage_v"] = limits["isc_final_voltage_v"]
    if ("settling_band_v" in normalized_limits) != ("settling_limit_s" in normalized_limits):
        raise ContractError("limits.settling_band_v and limits.settling_limit_s must be supplied together")
    if "settling_limit_s" in normalized_limits and normalized_limits["settling_limit_s"] <= 0:
        raise ContractError("limits.settling_limit_s must be greater than zero")
    if "terminal_min_v" in normalized_limits and "terminal_max_v" in normalized_limits and normalized_limits["terminal_min_v"] > normalized_limits["terminal_max_v"]:
        raise ContractError("limits.terminal_min_v must not exceed limits.terminal_max_v")
    if "isc_a" in normalized_limits and out["source"]["capacitance_f"] != 0:
        raise ContractError("limits.isc_a requires zero source.capacitance_f in schema version 1")
    out["limits"] = normalized_limits

    for key in (
        "isc_extrapolation", "isc_mode", "isc_fit_points_k", "isc_fit_voltage_max_v",
        "isc_extrapolation_distance_max_v", "isc_max_extrapolation_distance_v",
        "isc_final_voltage_min_v", "isc_final_voltage_max_v", "current_full_scale_a",
    ):
        if key in exp:
            out[key] = exp[key]

    if "adapter_parameters" in exp:
        params = _json_value(exp["adapter_parameters"], "adapter_parameters")
        if not isinstance(params, dict):
            raise ContractError("adapter_parameters must be a mapping")
        out["adapter_parameters"] = params

    period = out["protocol"]["point_period_s"]
    last_offset = out["protocol"]["sample_offsets_s"][-1]
    first_offset = out["protocol"]["sample_offsets_s"][0]
    for condition in normalized_conditions:
        if condition["settle_s"] + first_offset < out["protocol"]["transition_s"]:
            raise ContractError(f"condition {condition['id']!r} first sample must occur at or after transition completion")
        if condition["settle_s"] + last_offset >= period:
            raise ContractError(f"condition {condition['id']!r} samples must finish strictly before the next command")
    if "settling_limit_s" in normalized_limits and normalized_limits["settling_limit_s"] >= period:
        raise ContractError("limits.settling_limit_s must be shorter than the point observation period")
    return out


def normalize_condition(condition: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize one condition using the same defaults and strict keys as v1."""
    c = _mapping(condition, "condition")
    _keys(c, _CONDITION_KEYS, {"id", "temperature_c", "supply_v", "settle_s", "max_timestep_s"}, "condition")
    parameters = _json_value(c.get("parameters", {}), "condition.parameters")
    if not isinstance(parameters, dict):
        raise ContractError("condition.parameters must be a mapping")
    seed = c.get("seed", 0)
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ContractError("condition.seed must be an integer")
    return {
        "id": _path_id(c["id"], "condition.id"),
        "temperature_c": _number(c["temperature_c"], "condition.temperature_c", minimum=-273.15),
        "supply_v": _number(c["supply_v"], "condition.supply_v", minimum=0),
        "settle_s": _number(c["settle_s"], "condition.settle_s", minimum=0),
        "max_timestep_s": _number(c["max_timestep_s"], "condition.max_timestep_s", positive=True),
        "seed": seed,
        "parameters": parameters,
    }
