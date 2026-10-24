"""Deterministic physical command and observation schedules for screening."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .contracts import ContractError, normalize_condition, normalize_experiment


def build_schedule(experiment: Mapping[str, Any], condition: Mapping[str, Any]) -> dict[str, Any]:
    """Expand one condition into command PWL, sample times, and full horizons."""
    exp = normalize_experiment(experiment)
    if not isinstance(condition, Mapping):
        raise ContractError("condition must be a mapping")
    cid = condition.get("id")
    normalized_condition = normalize_condition(condition)
    matches = [c for c in exp["conditions"] if c["id"] == normalized_condition["id"]]
    if len(matches) != 1:
        raise ContractError(f"condition id {normalized_condition['id']!r} is not present exactly once in experiment")
    cond = matches[0]
    if cond != normalized_condition:
        raise ContractError(f"condition {cond['id']!r} differs from its experiment definition")
    protocol = exp["protocol"]
    pre = protocol["precondition_s"]
    period = protocol["point_period_s"]
    transition = protocol["transition_s"]
    settle = cond["settle_s"]
    offsets = protocol["sample_offsets_s"]
    max_step = cond["max_timestep_s"]

    # SPICE's maximum internal step must resolve the commanded ramp and all
    # adjacent observation/sample spacings used by the contract.
    spacings = [transition]
    spacings.extend(b - a for a, b in zip(offsets, offsets[1:]))
    spacings.extend([settle + offsets[0] - transition, period - (settle + offsets[-1])])
    shortest = min(s for s in spacings if s > 0)
    if max_step > shortest + max(1e-15, shortest * 1e-12):
        raise ContractError(f"condition {cid!r} max_timestep_s must not exceed shortest transition/sample spacing ({shortest:g} s)")

    points = []
    pwl: list[tuple[float, float]] = [(0.0, protocol["initial_voltage_v"])]
    if pre > 0:
        pwl.append((pre, protocol["initial_voltage_v"]))
    previous = protocol["initial_voltage_v"]
    for index, command in enumerate(protocol["commands_v"]):
        step_at = pre + index * period
        transition_end = step_at + transition
        sample_times = [step_at + settle + offset for offset in offsets]
        observation_end = step_at + period
        if any(t >= observation_end for t in sample_times):
            raise ContractError(f"condition {cid!r} samples must finish strictly before the next transition")
        # The ramp begins at the command start and reaches the target by its end.
        if pwl[-1][0] == step_at:
            pwl[-1] = (step_at, previous)
        else:
            pwl.append((step_at, previous))
        pwl.append((transition_end, command))
        points.append({
            "index": index,
            "command_v": command,
            "step_at_s": step_at,
            "sample_times_s": sample_times,
            "observation_end_s": observation_end,
        })
        previous = command

    stop = pre + len(protocol["commands_v"]) * period
    return {"points": points, "pwl": pwl, "stop_s": stop}
